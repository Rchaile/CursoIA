"""Servicio de documentación (HU-07, CU-06, CP-08; docs/04, docs/05, docs/06 paso 1, docs/07).

Altas:
- `crear_documento`: valida sección (tabla propia) y tipo de documento (catálogo `TIPO_DOCUMENTO`).
- `cargar_version`: valida formato (lista blanca de extensión + firma del contenido) y tamaño (20 MB),
  calcula SHA-256, verifica duplicado y solapamiento de vigencia **antes** de insertar, guarda el
  archivo en `ARCHIVOS_DIR/{documento_id}/{version_id}.{ext}`, deja la versión `CARGADA` y encola
  `INGESTA_DOCUMENTO` en la **misma transacción** que la auditoría. El trabajo no se procesa acá (T-13).

Vigencia (docs/04, "Reglas de integridad clave"): si la versión nueva no trae `vigencia_hasta` y el
documento tiene una versión con vigencia abierta que empezó antes, esa versión se cierra en
`vigencia_desde - 1 día` dentro de la misma transacción. Cualquier otro cruce → 409. El EXCLUDE de la
base queda como respaldo ante cargas concurrentes.

Listados (`listar_documentos`, `listar_versiones`) y baja (`dar_de_baja_version`): ver cada función.

Errores de integridad concurrentes (SQLSTATE 23505 / 23P01) → 409 con mensaje genérico: el motivo no
se deduce del SQLSTATE (ver docs/04, desvío "a"). Nunca se loguea el contenido ni el nombre del archivo.
"""

import hashlib
import logging
import os
import re
import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflicto, NoEncontrado
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.service import registrar
from app.modules.documentacion.models import Documento, DocumentoVersion, EstadoVersion, Fragmento, Seccion
from app.modules.documentacion.schemas import (
    DocumentoCrear,
    DocumentoCreado,
    DocumentoResumen,
    PaginaDocumentos,
    VersionCargada,
    VersionResumen,
)

log = logging.getLogger("aima.documentacion")

TAMANO_MAX_BYTES = 20 * 1024 * 1024  # docs/07: tamaño máx. 20 MB
TIPO_CATALOGO_DOCUMENTO = "TIPO_DOCUMENTO"
TIPO_TRABAJO_INGESTA = "INGESTA_DOCUMENTO"

# Extensión recibida -> formato de docs/04 (`formato IN ('pdf','jpg','png','csv','txt')`).
EXTENSIONES: dict[str, str] = {
    "pdf": "pdf",
    "jpg": "jpg",
    "jpeg": "jpg",
    "png": "png",
    "csv": "csv",
    "txt": "txt",
}
_FIRMAS_BINARIAS: dict[str, bytes] = {
    "pdf": b"%PDF-",
    "png": b"\x89PNG\r\n\x1a\n",
    "jpg": b"\xff\xd8\xff",
}
CODIFICACIONES_TEXTO: tuple[str, ...] = ("utf-8", "cp1252")
# Tipo con el que se sirve el original: sale del formato validado en la carga, nunca del cliente.
TIPOS_MIME: dict[str, str] = {
    "pdf": "application/pdf",
    "jpg": "image/jpeg",
    "png": "image/png",
    "csv": "text/csv",
    "txt": "text/plain",
}
# Controles C0 que no aparecen en texto (incluye NUL); se permiten tab, saltos de línea y form feed.
_CONTROL_BINARIO = re.compile(rb"[\x00-\x08\x0b\x0e-\x1f\x7f]")
_CONTROL_C1 = re.compile("[\x80-\x9f]")
_SQLSTATE_CONCURRENCIA = {"23505", "23P01"}  # unique_violation, exclusion_violation


# ---------------------------------------------------------------------------- validación de archivo
def detectar_formato(nombre_archivo: str | None, contenido: bytes) -> str:
    """Formato de docs/04 a partir de la extensión, verificado contra el contenido.

    Sustituto de `python-magic` (docs/07), que no está entre las dependencias: firma de PDF/PNG/JPEG y,
    para TXT/CSV, texto UTF-8 sin bytes nulos.
    """
    if not contenido:
        raise AppError("ARCHIVO_VACIO", "El archivo está vacío.", 422, campo="archivo")
    if len(contenido) > TAMANO_MAX_BYTES:
        raise AppError(
            "ARCHIVO_DEMASIADO_GRANDE", "El archivo supera el tamaño máximo de 20 MB.", 413, campo="archivo"
        )
    extension = Path(nombre_archivo or "").suffix.lower().removeprefix(".")
    formato = EXTENSIONES.get(extension)
    if formato is None:
        raise AppError(
            "FORMATO_NO_PERMITIDO",
            "Formato no permitido. Se aceptan archivos PDF, JPG, PNG, CSV o TXT.",
            422,
            campo="archivo",
        )
    firma = _FIRMAS_BINARIAS.get(formato)
    if firma is not None:
        valido = contenido.startswith(firma)
    else:
        valido = _es_texto(contenido)
    if not valido:
        raise AppError(
            "CONTENIDO_NO_COINCIDE",
            "El contenido del archivo no corresponde a su extensión.",
            422,
            campo="archivo",
        )
    return formato


def _es_texto(contenido: bytes) -> bool:
    """Texto plano: sin firma binaria, sin caracteres de control (salvo tab, saltos y form feed) y
    decodificable como UTF-8 o, si no, como cp1252 (planillas exportadas por Excel en Windows).

    Latin-1 no se prueba aparte: decodifica cualquier byte, y los únicos que agrega sobre cp1252 son
    controles C1 (0x81, 0x8D, 0x8F, 0x90, 0x9D), propios de contenido binario.
    Después de decodificar se rechazan los controles C1 (U+0080..U+009F), que en UTF-8 llegan como
    bytes válidos (p. ej. `\xc2\x85`). En cp1252 esos bytes son caracteres imprimibles (€, “, …).
    """
    if any(contenido.startswith(f) for f in _FIRMAS_BINARIAS.values()):
        return False
    if _CONTROL_BINARIO.search(contenido):
        return False
    for codificacion in CODIFICACIONES_TEXTO:
        try:
            texto = contenido.decode(codificacion)
        except UnicodeDecodeError:
            continue
        return not _CONTROL_C1.search(texto)
    return False


def validar_vigencia(vigencia_desde: date, vigencia_hasta: date | None) -> None:
    if vigencia_hasta is not None and vigencia_hasta < vigencia_desde:
        raise AppError(
            "VIGENCIA_INVERTIDA",
            "La fecha de fin de vigencia no puede ser anterior a la de inicio.",
            422,
            campo="vigencia_hasta",
        )


# ---------------------------------------------------------------------------- dependencias de otros módulos
def _codigo_tipo_documento(session: Session, tipo_documento_id: int) -> str | None:
    """Código del tipo de documento activo, o None si no existe / no es `TIPO_DOCUMENTO` / está inactivo.

    PROVISORIO: lectura directa de `catalogos` (dueño: `administracion`) porque ese módulo todavía no
    expone un `service`. Reemplazar por `administracion.service` cuando exista.
    """
    from app.modules.administracion.models import Catalogo

    return session.scalar(
        select(Catalogo.codigo).where(
            Catalogo.id == tipo_documento_id,
            Catalogo.tipo == TIPO_CATALOGO_DOCUMENTO,
            Catalogo.activo.is_(True),
        )
    )


def _encolar_ingesta(session: Session, version_id: uuid.UUID, usuario_id: uuid.UUID | None) -> None:
    """Encola `INGESTA_DOCUMENTO` en la transacción del llamador (sin commit; lo procesa el worker, T-13)."""
    from app.workers.cola import encolar

    encolar(session, TIPO_TRABAJO_INGESTA, version_id, creado_por=usuario_id)


# ---------------------------------------------------------------------------- documentos
def crear_documento(session: Session, datos: DocumentoCrear, usuario_id: uuid.UUID | None) -> DocumentoCreado:
    seccion_activa = session.scalar(
        select(Seccion.id).where(Seccion.id == datos.seccion_id, Seccion.activo.is_not(False))
    )
    if seccion_activa is None:
        raise AppError(
            "SECCION_INVALIDA", "La sección indicada no existe o no está activa.", 422, "seccion_id"
        )
    codigo_tipo = _codigo_tipo_documento(session, datos.tipo_documento_id)
    if codigo_tipo is None:
        raise AppError(
            "TIPO_DOCUMENTO_INVALIDO",
            "El tipo de documento indicado no existe o no está activo.",
            422,
            "tipo_documento_id",
        )
    try:
        documento = Documento(
            seccion_id=datos.seccion_id,
            tipo_documento_id=datos.tipo_documento_id,
            titulo=datos.titulo,
            responsable_id=usuario_id,  # decisión 2026-12-03: el responsable es quien lo crea
            creado_por=usuario_id,
        )
        session.add(documento)
        session.flush()
        registrar(
            session,
            accion=Accion.DOCUMENTO_CREADO,
            usuario_id=usuario_id,
            entidad="documento",
            entidad_id=documento.id,
            detalle={"codigo": codigo_tipo},
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(documento)
    return DocumentoCreado.model_validate(documento)


# ---------------------------------------------------------------------------- versiones
@dataclass(frozen=True)
class _Rango:
    desde: date
    hasta: date | None  # None = sin fin


def _se_solapan(a: _Rango, b: _Rango) -> bool:
    # Rangos cerrados '[]' (igual que el EXCLUDE): a.desde <= b.hasta AND b.desde <= a.hasta.
    return (b.hasta is None or a.desde <= b.hasta) and (a.hasta is None or b.desde <= a.hasta)


def _texto_rango(r: _Rango) -> str:
    hasta = r.hasta.isoformat() if r.hasta else "sin fecha de fin"
    return f"desde {r.desde.isoformat()} hasta {hasta}"


def _planificar_vigencia(
    existentes: list[DocumentoVersion], nueva: _Rango
) -> tuple[DocumentoVersion | None, date | None]:
    """Decide si hay que cerrar la versión abierta anterior y verifica que no haya solapamiento.

    Devuelve `(version_a_cerrar, nuevo_hasta)` o `(None, None)`. Lanza 409 `VIGENCIA_SOLAPADA`.
    """
    a_cerrar: DocumentoVersion | None = None
    nuevo_hasta: date | None = None
    abierta = next((v for v in existentes if v.vigencia_hasta is None), None)
    if nueva.hasta is None and abierta is not None and abierta.vigencia_desde < nueva.desde:
        a_cerrar, nuevo_hasta = abierta, nueva.desde - timedelta(days=1)
    for v in sorted(existentes, key=lambda x: x.numero):
        rango = _Rango(v.vigencia_desde, nuevo_hasta if v is a_cerrar else v.vigencia_hasta)
        if _se_solapan(rango, nueva):
            # Una versión ARCHIVADA sigue ocupando su vigencia (decisión 2026-12-03): se aclara en el mensaje.
            baja = " (dada de baja)" if getattr(v, "estado", None) == EstadoVersion.ARCHIVADA else ""
            raise Conflicto(
                "VIGENCIA_SOLAPADA",
                f"La vigencia indicada se superpone con la versión {v.numero}{baja} del documento "
                f"({_texto_rango(rango)}).",
                campo="vigencia_desde",
            )
    return a_cerrar, nuevo_hasta


def ruta_absoluta(ruta_archivo: str, archivos_dir: Path) -> Path:
    """Resuelve `ruta_archivo` (relativa, `{documento_id}/{version_id}.{ext}`) contra `ARCHIVOS_DIR`.

    Se guarda relativa para que mover el volumen o cambiar `ARCHIVOS_DIR` no rompa las versiones. Lanza
    `ValueError` si la ruta es absoluta o sale de `archivos_dir` (error de datos, nunca entrada del usuario).
    """
    relativa = Path(ruta_archivo)
    if relativa.is_absolute() or relativa.anchor or ".." in relativa.parts:
        raise ValueError("ruta_archivo debe ser relativa a ARCHIVOS_DIR.")
    return archivos_dir / relativa


def _guardar_archivo(destino: Path, contenido: bytes) -> None:
    """Escritura atómica: archivo temporal en el mismo directorio + `os.replace`."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".tmp")
    try:
        with open(temporal, "xb") as f:
            f.write(contenido)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporal, destino)
    finally:
        temporal.unlink(missing_ok=True)


def _borrar_archivo(destino: Path) -> None:
    try:
        destino.unlink(missing_ok=True)
    except OSError as exc:  # no impide informar el error original
        log.warning("no se pudo borrar un archivo huérfano (%s)", type(exc).__name__)


def _sqlstate(exc: IntegrityError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


def _conflicto_concurrente() -> Conflicto:
    return Conflicto(
        "CONFLICTO_CONCURRENTE",
        "No se pudo guardar la versión porque entró en conflicto con otra carga simultánea. "
        "Revisá las versiones del documento e intentá de nuevo.",
    )


def cargar_version(
    session: Session,
    *,
    documento_id: uuid.UUID,
    nombre_archivo: str | None,
    contenido: bytes,
    vigencia_desde: date,
    vigencia_hasta: date | None,
    usuario_id: uuid.UUID | None,
    archivos_dir: Path,
) -> VersionCargada:
    """Carga una versión nueva (ver docstring del módulo). Hace commit; ante cualquier error, rollback."""
    formato = detectar_formato(nombre_archivo, contenido)
    validar_vigencia(vigencia_desde, vigencia_hasta)
    hash_sha256 = hashlib.sha256(contenido).hexdigest()

    destino: Path | None = None
    try:
        # Bloquea el documento: serializa las cargas de versiones del mismo documento (número y vigencia).
        documento = session.scalar(select(Documento).where(Documento.id == documento_id).with_for_update())
        if documento is None:
            raise NoEncontrado("El documento no existe.")
        if documento.activo is False:
            raise Conflicto(
                "DOCUMENTO_INACTIVO", "El documento está dado de baja: no admite versiones nuevas."
            )

        duplicado = session.scalar(
            select(DocumentoVersion.id).where(DocumentoVersion.hash_sha256 == hash_sha256).limit(1)
        )
        if duplicado is not None:
            raise Conflicto(
                "ARCHIVO_DUPLICADO",
                "Este archivo ya fue cargado como versión de un documento. No se admiten archivos repetidos.",
                campo="archivo",
            )

        existentes = list(
            session.scalars(select(DocumentoVersion).where(DocumentoVersion.documento_id == documento_id))
        )
        a_cerrar, nuevo_hasta = _planificar_vigencia(existentes, _Rango(vigencia_desde, vigencia_hasta))
        if a_cerrar is not None:
            a_cerrar.vigencia_hasta = nuevo_hasta
            a_cerrar.modificado_por = usuario_id
            session.flush()

        numero = (
            session.scalar(
                select(func.max(DocumentoVersion.numero)).where(DocumentoVersion.documento_id == documento_id)
            )
            or 0
        ) + 1
        version_id = uuid.uuid4()
        ruta_relativa = f"{documento_id}/{version_id}.{formato}"
        destino = ruta_absoluta(ruta_relativa, archivos_dir)
        version = DocumentoVersion(
            id=version_id,
            documento_id=documento_id,
            numero=numero,
            vigencia_desde=vigencia_desde,
            vigencia_hasta=vigencia_hasta,
            formato=formato,
            ruta_archivo=ruta_relativa,
            hash_sha256=hash_sha256,
            estado=EstadoVersion.CARGADA,
            creado_por=usuario_id,
        )
        session.add(version)
        session.flush()
        _encolar_ingesta(session, version_id, usuario_id)
        recursos = [f"documento:{documento_id}"]
        if a_cerrar is not None:
            recursos.append(f"version_cerrada:{a_cerrar.id}")
        registrar(
            session,
            accion=Accion.VERSION_CARGADA,
            usuario_id=usuario_id,
            entidad="documento_version",
            entidad_id=version_id,
            detalle={
                "recurso": recursos,
                "formato": formato,
                "numero_version": numero,
                "estado": EstadoVersion.CARGADA.value,
            },
        )
        try:
            _guardar_archivo(destino, contenido)
        except OSError:
            destino = None  # _guardar_archivo ya limpió el temporal; no hay archivo final
            raise AppError(
                "ERROR_ALMACENAMIENTO",
                "No se pudo guardar el archivo. Intentá de nuevo en unos minutos.",
                500,
            ) from None
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if destino is not None:
            _borrar_archivo(destino)
        if _sqlstate(exc) in _SQLSTATE_CONCURRENCIA:
            raise _conflicto_concurrente() from None
        raise
    except Exception:
        session.rollback()
        if destino is not None:
            _borrar_archivo(destino)
        raise

    return VersionCargada(
        id=version.id,
        documento_id=version.documento_id,
        numero=version.numero,
        vigencia_desde=version.vigencia_desde,
        vigencia_hasta=version.vigencia_hasta,
        formato=version.formato,
        hash_sha256=version.hash_sha256,
        estado=version.estado,
        version_cerrada_id=a_cerrar.id if a_cerrar is not None else None,
    )


# ---------------------------------------------------------------------------- listados
def listar_documentos(session: Session, pagina: int, tamano: int) -> PaginaDocumentos:
    """Documentos del más reciente al más antiguo, con su última versión (estado de procesamiento)."""
    total = session.scalar(select(func.count()).select_from(Documento)) or 0
    documentos = list(
        session.scalars(
            select(Documento)
            .order_by(Documento.creado_en.desc(), Documento.id.desc())
            .limit(tamano)
            .offset((pagina - 1) * tamano)
        )
    )
    ids = [d.id for d in documentos]
    cantidades: dict[uuid.UUID, int] = {}
    ultimas: dict[uuid.UUID, DocumentoVersion] = {}
    if ids:
        cantidades = {
            doc_id: cantidad
            for doc_id, cantidad in session.execute(
                select(DocumentoVersion.documento_id, func.count())
                .where(DocumentoVersion.documento_id.in_(ids))
                .group_by(DocumentoVersion.documento_id)
            )
        }
        maximos = (
            select(DocumentoVersion.documento_id, func.max(DocumentoVersion.numero).label("numero"))
            .where(DocumentoVersion.documento_id.in_(ids))
            .group_by(DocumentoVersion.documento_id)
            .subquery()
        )
        ultimas = {
            v.documento_id: v
            for v in session.scalars(
                select(DocumentoVersion).join(
                    maximos,
                    (DocumentoVersion.documento_id == maximos.c.documento_id)
                    & (DocumentoVersion.numero == maximos.c.numero),
                )
            )
        }
    secciones = {
        sec.id: sec
        for sec in session.scalars(select(Seccion).where(Seccion.id.in_({d.seccion_id for d in documentos})))
    }
    items = [
        DocumentoResumen(
            id=d.id,
            seccion_id=d.seccion_id,
            seccion_nombre=secciones[d.seccion_id].nombre if d.seccion_id in secciones else None,
            modulo_id=secciones[d.seccion_id].modulo_id if d.seccion_id in secciones else None,
            tipo_documento_id=d.tipo_documento_id,
            titulo=d.titulo,
            activo=d.activo,
            creado_en=d.creado_en,
            cantidad_versiones=cantidades.get(d.id, 0),
            ultima_version=VersionResumen.model_validate(ultimas[d.id]) if d.id in ultimas else None,
        )
        for d in documentos
    ]
    return PaginaDocumentos(items=items, total=total, pagina=pagina, tamano=tamano)


def listar_versiones(session: Session, documento_id: uuid.UUID) -> list[VersionResumen]:
    """Todas las versiones del documento (historial sin pérdida, HU-08), de la más nueva a la más vieja."""
    if session.get(Documento, documento_id) is None:
        raise NoEncontrado("El documento no existe.")
    versiones = session.scalars(
        select(DocumentoVersion)
        .where(DocumentoVersion.documento_id == documento_id)
        .order_by(DocumentoVersion.numero.desc())
    )
    return [VersionResumen.model_validate(v) for v in versiones]


# ---------------------------------------------------------------------------- baja
# Transiciones de estado de versión que hace este módulo (las de procesamiento son del worker, T-13).
# Baja = ARCHIVADA (docs/04): la versión queda en el historial pero deja de usarse. No se da de baja
# mientras el worker la procesa (PROCESANDO), para no competir con él por el estado.
TRANSICIONES_VERSION: dict[EstadoVersion, set[EstadoVersion]] = {
    EstadoVersion.CARGADA: {EstadoVersion.ARCHIVADA},
    EstadoVersion.INDEXADA: {EstadoVersion.ARCHIVADA},
    EstadoVersion.PARA_REVISION: {EstadoVersion.ARCHIVADA, EstadoVersion.CARGADA},  # CARGADA: reintento
    EstadoVersion.VIGENCIA_CERRADA: {EstadoVersion.ARCHIVADA},
    EstadoVersion.PROCESANDO: set(),
    EstadoVersion.ARCHIVADA: set(),
}


@dataclass(frozen=True)
class ArchivoOriginal:
    ruta: Path
    nombre: str
    tipo_mime: str
    en_linea: bool  # False: se descarga (CSV)


def _codificacion_de(ruta: Path) -> str:
    """Codificación para el `charset`: la misma regla que en la carga (UTF-8 o, si no, cp1252)."""
    try:
        ruta.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return "windows-1252"
    return "utf-8"


def obtener_original(session: Session, version_id: uuid.UUID, archivos_dir: Path) -> ArchivoOriginal:
    """Archivo tal como se subió, de cualquier versión (también archivadas: una consulta vieja las cita)."""
    fila = session.execute(
        select(
            Documento.titulo, DocumentoVersion.numero, DocumentoVersion.formato, DocumentoVersion.ruta_archivo
        )
        .join(Documento, Documento.id == DocumentoVersion.documento_id)
        .where(DocumentoVersion.id == version_id)
    ).one_or_none()
    if fila is None:
        raise NoEncontrado("La versión no existe.")
    no_disponible = AppError(
        "ARCHIVO_NO_DISPONIBLE", "No se pudo abrir el archivo de esta versión. Avisá a Sistemas.", 404
    )
    try:
        ruta = ruta_absoluta(fila.ruta_archivo, archivos_dir)
        if not ruta.is_file():
            raise FileNotFoundError
        tipo = TIPOS_MIME[fila.formato]
        if tipo.startswith("text/"):
            tipo = f"{tipo}; charset={_codificacion_de(ruta)}"
    except (OSError, ValueError) as exc:
        log.error("original no disponible: version_id=%s (%s)", version_id, type(exc).__name__)
        raise no_disponible from exc
    return ArchivoOriginal(
        ruta=ruta,
        nombre=f"{fila.titulo} v{fila.numero}.{fila.formato}",
        tipo_mime=tipo,
        en_linea=fila.formato != "csv",
    )


def dar_de_baja_version(
    session: Session, version_id: uuid.UUID, usuario_id: uuid.UUID | None
) -> VersionResumen:
    """Pasa la versión a `ARCHIVADA` y desactiva sus fragmentos, con auditoría en la misma transacción.

    La vigencia no se modifica (el historial conserva qué rigió y cuándo). Transición inválida → 409;
    cambio concurrente (`UPDATE ... WHERE estado = :esperado` sin filas) → 409.
    """
    try:
        version = session.get(DocumentoVersion, version_id)
        if version is None:
            raise NoEncontrado("La versión no existe.")
        anterior = version.estado
        if EstadoVersion.ARCHIVADA not in TRANSICIONES_VERSION[anterior]:
            if anterior is EstadoVersion.ARCHIVADA:
                raise Conflicto("VERSION_YA_DADA_DE_BAJA", "La versión ya estaba dada de baja.")
            raise Conflicto(
                "VERSION_EN_PROCESO",
                "La versión se está procesando. Esperá a que termine para darla de baja.",
            )
        resultado = session.execute(
            update(DocumentoVersion)
            .where(DocumentoVersion.id == version_id, DocumentoVersion.estado == anterior)
            .values(estado=EstadoVersion.ARCHIVADA, modificado_por=usuario_id, modificado_en=func.now())
            .execution_options(synchronize_session=False)
        )
        if resultado.rowcount != 1:  # type: ignore[attr-defined]
            raise Conflicto(
                "CONFLICTO_CONCURRENTE",
                "La versión cambió de estado mientras se procesaba la baja. Actualizá la pantalla e intentá de nuevo.",
            )
        desactivados = session.execute(
            update(Fragmento)
            .where(Fragmento.version_id == version_id, Fragmento.activo.is_(True))
            .values(activo=False, modificado_por=usuario_id, modificado_en=func.now())
            .execution_options(synchronize_session=False)
        ).rowcount  # type: ignore[attr-defined]
        registrar(
            session,
            accion=Accion.VERSION_DADA_DE_BAJA,
            usuario_id=usuario_id,
            entidad="documento_version",
            entidad_id=version_id,
            detalle={
                "recurso": [f"documento:{version.documento_id}"],
                "estado_anterior": anterior.value,
                "estado_nuevo": EstadoVersion.ARCHIVADA.value,
                "cantidad": desactivados,
            },
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(version)
    return VersionResumen.model_validate(version)


def reintentar_ingesta(
    session: Session, version_id: uuid.UUID, usuario_id: uuid.UUID | None
) -> VersionResumen:
    """Vuelve a encolar la indexación de una versión `PARA_REVISION` (p. ej. se cortó o falló la IA).

    Pasa a `CARGADA` y se procesa desde el principio: los fragmentos se guardan recién al final, en una
    sola transacción, así que una indexación cortada no deja nada a medias. Otro estado → 409.
    """
    try:
        version = session.get(DocumentoVersion, version_id)
        if version is None:
            raise NoEncontrado("La versión no existe.")
        if EstadoVersion.CARGADA not in TRANSICIONES_VERSION[version.estado]:
            raise Conflicto(
                "VERSION_NO_REINTENTABLE",
                "Solo se puede reintentar la indexación de una versión que está Para revisión.",
            )
        # La guarda real es el UPDATE condicionado: dos pedidos a la vez no encolan dos trabajos.
        resultado = session.execute(
            update(DocumentoVersion)
            .where(DocumentoVersion.id == version_id, DocumentoVersion.estado == EstadoVersion.PARA_REVISION)
            .values(
                estado=EstadoVersion.CARGADA,
                motivo_revision=None,
                modificado_por=usuario_id,
                modificado_en=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
        if resultado.rowcount != 1:  # type: ignore[attr-defined]
            raise Conflicto(
                "CONFLICTO_CONCURRENTE",
                "La versión cambió de estado en el medio. Actualizá la pantalla e intentá de nuevo.",
            )
        _encolar_ingesta(session, version_id, usuario_id)
        registrar(
            session,
            accion=Accion.VERSION_REINTENTADA,
            usuario_id=usuario_id,
            entidad="documento_version",
            entidad_id=version_id,
            detalle={
                "recurso": [f"documento:{version.documento_id}"],
                "estado_anterior": EstadoVersion.PARA_REVISION.value,
                "estado_nuevo": EstadoVersion.CARGADA.value,
            },
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    session.refresh(version)
    return VersionResumen.model_validate(version)


def listar_modulos_activos(session: Session) -> list[tuple[int, str, str]]:
    """Módulos activos `(id, codigo, nombre)` ordenados por nombre (catálogo para formularios)."""
    from app.modules.documentacion.models import Modulo

    filas = session.execute(
        select(Modulo.id, Modulo.codigo, Modulo.nombre)
        .where(Modulo.activo.is_not(False))
        .order_by(Modulo.nombre, Modulo.id)
    ).all()
    return [(f.id, f.codigo, f.nombre) for f in filas]


def listar_secciones_activas(session: Session) -> list[tuple[int, str, str, int]]:
    """Secciones activas `(id, codigo, nombre, modulo_id)` ordenadas por nombre.

    `secciones` no tiene columna `codigo` (docs/04): se devuelve el `id` como texto.
    """
    filas = session.execute(
        select(Seccion.id, Seccion.nombre, Seccion.modulo_id)
        .where(Seccion.activo.is_not(False))
        .order_by(Seccion.nombre, Seccion.id)
    ).all()
    return [(f.id, str(f.id), f.nombre, f.modulo_id) for f in filas]


def versiones_actuales(session: Session, version_ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Por cada versión, el número de la versión más nueva indexada de su documento (RF-11).

    Misma definición que el recuperador: estados `INDEXADA` o `VIGENCIA_CERRADA`."""
    if not version_ids:
        return {}
    from sqlalchemy.orm import aliased

    from app.modules.documentacion.models import DocumentoVersion

    otra = aliased(DocumentoVersion)
    actual = (
        select(func.max(otra.numero))
        .where(
            otra.documento_id == DocumentoVersion.documento_id,
            otra.estado.in_([EstadoVersion.INDEXADA, EstadoVersion.VIGENCIA_CERRADA]),
        )
        .scalar_subquery()
    )
    filas = session.execute(
        select(DocumentoVersion.id, actual).where(DocumentoVersion.id.in_(version_ids))
    ).all()
    return {f[0]: f[1] for f in filas if f[1] is not None}
