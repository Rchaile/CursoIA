"""Handler `INGESTA_DOCUMENTO` (docs/06 "Pipeline de ingesta", EX-09, CP-08).

Pasos y transacciones (cortas: nunca se mantiene una transacción abierta mientras se llama a la IA):

1. *Inicio* (tx): bloquea la versión. `ARCHIVADA` / `VIGENCIA_CERRADA` → trabajo OK sin procesar
   (salteada). `INDEXADA` / `PARA_REVISION` → OK sin procesar (trabajo duplicado). `CARGADA` (o
   `PROCESANDO` de un worker caído) → `PROCESANDO`.
2. Extracción por formato (PDF en un proceso aparte con tiempo máximo y tope de páginas) y validación
   EX-09. Problema del archivo o EX-09 → (tx) `PARA_REVISION` con motivo y trabajo OK: reintentar no
   cambia el resultado. Sin OCR (decisión de la desarrolladora): imágenes y escaneos → `PARA_REVISION`.
3. Fragmentación y anonimización modo entrada de cada fragmento **y de cada título de sección**: los
   embeddings y la tabla `fragmentos` reciben solo texto anonimizado (principio 3). Embeddings por
   `gateway_ia` en lotes (`lote_embeddings`, 8 por defecto).
   **Anonimización no bloqueante en documentos (ADR-018, decisión de la desarrolladora 2026-12-05):** los
   datos detectados se reemplazan igual por marcadores (`<DNI>`, `<CUIL>`...), pero los motivos
   residuales (`NUMERO_RESIDUAL`, `CONTEXTO_SIN_MARCAR`, `EMAIL_RESIDUAL`, `CUIL_DV_INVALIDO`) **no**
   frenan la ingesta: los documentos institucionales traen normas y códigos largos ("ISO 9001-2015") que
   la red residual toma como posibles DNI. Se indexa y se registran solo códigos y cantidades (log y
   auditoría). Solo bloquean (`PARA_REVISION`): `TEXTO_EXCEDIDO`, un resultado vacío y una incompletitud
   sin motivo informado (falla cerrada ante un anonimizador que no explica por qué). Las consultas, el
   asunto, el motivo, la salida del LLM y el conocimiento siguen en falla cerrada (no pasan por acá).
4. *Guardado* (tx): borra los fragmentos previos de la versión, inserta los nuevos, versión
   `INDEXADA`, trabajo OK. Todo o nada: reprocesar no duplica fragmentos.

Dueño del trabajo: cada transacción verifica primero que el trabajo siga siendo de este worker
(`cola.es_duenio`, lease = id + intentos al tomarlo); entre pasos largos se renueva el lease
(`cola.latido`). Si otro worker lo retomó (lease vencido), este no escribe nada y abandona.

Fallas transitorias (IA caída, error inesperado) → (tx) la versión vuelve a `CARGADA` y el trabajo
se reintenta con backoff; al agotar `MAX_INTENTOS` → versión `PARA_REVISION` y trabajo `ERROR`.
Circuito de IA abierto → el trabajo se devuelve sin consumir intento.

Auditoría: `VERSION_PROCESADA` (acción del sistema, `usuario_id` None) en la misma transacción que el
estado final `INDEXADA` o `PARA_REVISION`; el detalle lleva solo `estado`, `motivo_codigo` y `cantidad`.
Con `INDEXADA`, `motivo_codigo` es `None` o la lista de motivos residuales de anonimización (ADR-018).

Los logs llevan solo ids opacos y códigos de resultado: nunca texto del documento ni nombres de archivo.

Desvío de módulos (provisorio, ver reporte de T-13): las tablas `documento_versiones` y `fragmentos`
son de `documentacion`, pero su `service` todavía no expone funciones para el worker; los accesos
están concentrados en las funciones `_tx_*` / `_set_version` de este archivo.
"""

import logging
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from app.gateway_ia import IACircuitoAbierto, IAError, IATimeout
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.service import registrar
from app.modules.documentacion.models import DocumentoVersion, EstadoVersion, Fragmento
from app.modules.documentacion.service import ruta_absoluta
from app.workers import cola
from app.workers.extraccion import (
    MAX_PAGINAS_PDF,
    MOTIVOS_EX09,
    TIMEOUT_EXTRACCION_PDF_S,
    ArchivoNoDisponible,
    DemasiadasPaginas,
    ExtraccionExcedida,
    ExtraccionFallida,
    TextoExtraido,
    codigo_ex09,
    extraer_con_tope,
)
from app.workers.fragmentacion import FragmentoTexto, fragmentar

log = logging.getLogger("aima.worker.ingesta")

TIPO = "INGESTA_DOCUMENTO"
LOTE_EMBEDDINGS = 8  # por defecto; configurable con IA_LOTE_EMBEDDINGS (run.py)
ESTADOS_SALTEADOS = frozenset({EstadoVersion.ARCHIVADA, EstadoVersion.VIGENCIA_CERRADA})
ESTADOS_YA_PROCESADOS = frozenset({EstadoVersion.INDEXADA, EstadoVersion.PARA_REVISION})

_N = cola.MAX_INTENTOS
MOTIVO_SIN_ARCHIVO = "No se encontró el archivo de la versión."
MOTIVO_ILEGIBLE = "No se pudo leer el archivo: está dañado, cifrado o tiene un formato no soportado."
MOTIVO_DEMASIADAS_PAGINAS = f"El PDF supera el máximo de {MAX_PAGINAS_PDF} páginas que se pueden indexar."
MOTIVO_SIN_FRAGMENTOS = "El documento no tiene texto para indexar."
MOTIVO_ANONIMIZACION = (
    "No se pudo anonimizar una parte del texto del documento: el anonimizador no devolvió un resultado "
    "utilizable. Revisá el archivo (que tenga texto seleccionable y no esté dañado) y volvé a cargarlo."
)
MOTIVO_ANONIMIZACION_EXCEDIDO = (
    "Una parte del texto del documento es demasiado larga para anonimizarla de forma segura. "
    "Dividí el documento en archivos más chicos y volvé a cargarlos."
)
MOTIVO_AGOTADO = f"No se pudo indexar el documento después de {_N} intentos (servicio de IA no disponible)."
MOTIVO_AGOTADO_TIMEOUT = (
    f"No se pudo indexar el documento después de {_N} intentos: el servicio de IA no respondió dentro "
    "del tiempo límite (documento grande o IA lenta)."
)
MOTIVO_AGOTADO_ERROR = f"No se pudo indexar el documento después de {_N} intentos por un error interno."
MOTIVO_AGOTADO_INTERRUMPIDO = (
    f"No se pudo indexar el documento después de {_N} intentos: el procesamiento se interrumpió."
)

# Código (va a auditoría como `motivo_codigo`) → texto para la pantalla (`motivo_revision`).
MOTIVOS: dict[str, str] = {
    "SIN_ARCHIVO": MOTIVO_SIN_ARCHIVO,
    "ILEGIBLE": MOTIVO_ILEGIBLE,
    "EXTRACCION_EXCEDIDA": MOTIVO_ILEGIBLE,
    "DEMASIADAS_PAGINAS": MOTIVO_DEMASIADAS_PAGINAS,
    **MOTIVOS_EX09,
    "SIN_FRAGMENTOS": MOTIVO_SIN_FRAGMENTOS,
    "ANONIMIZACION_INCOMPLETA": MOTIVO_ANONIMIZACION,
    "TEXTO_EXCEDIDO": MOTIVO_ANONIMIZACION_EXCEDIDO,
    "AGOTADO_IA": MOTIVO_AGOTADO,
    "AGOTADO_TIMEOUT": MOTIVO_AGOTADO_TIMEOUT,
    "AGOTADO_ERROR": MOTIVO_AGOTADO_ERROR,
    "AGOTADO_INTERRUMPIDO": MOTIVO_AGOTADO_INTERRUMPIDO,
}


class ResultadoAnonimizacion(Protocol):
    """`texto` y `completo`; `motivos` (tupla de códigos) se lee con `getattr` porque los dobles de
    prueba pueden no traerlo: sin motivos, un `completo=False` bloquea (falla cerrada)."""

    texto: str
    completo: bool


# ADR-018: únicos motivos del anonimizador que frenan la ingesta de un documento. El resto (residuales:
# NUMERO_RESIDUAL, CONTEXTO_SIN_MARCAR, EMAIL_RESIDUAL, CUIL_DV_INVALIDO —este último ya se reemplazó por
# `<CUIL>`—) se registra y no bloquea. REAPARECE_ORIGINAL no aplica: la ingesta usa el modo entrada.
MOTIVO_TEXTO_EXCEDIDO = "TEXTO_EXCEDIDO"
MOTIVOS_BLOQUEANTES = frozenset({MOTIVO_TEXTO_EXCEDIDO})


Anonimizador = Callable[[str, Literal["entrada", "salida"]], ResultadoAnonimizacion]
CalculadorEmbeddings = Callable[[list[str]], Awaitable[list[list[float]]]]


@dataclass(frozen=True)
class DependenciasIngesta:
    sesiones: sessionmaker[Session]
    archivos_dir: Path
    anonimizar: Anonimizador
    embeddings: CalculadorEmbeddings
    modelo_embedding: str
    espera_circuito_s: float = 60.0
    lote_embeddings: int = LOTE_EMBEDDINGS
    timeout_extraccion_s: float = TIMEOUT_EXTRACCION_PDF_S
    max_paginas_pdf: int = MAX_PAGINAS_PDF


@dataclass(frozen=True)
class TrabajoTomado:
    id: int
    tipo: str
    ref_id: uuid.UUID
    intentos: int


class _AnonimizacionIncompleta(Exception):
    """Bloquea la ingesta (ADR-018). Lleva el código de motivo y la página del tramo, nunca texto."""

    def __init__(self, codigo: str, pagina: int | None) -> None:
        super().__init__(codigo)
        self.codigo = codigo
        self.pagina = pagina


def motivo_con_pagina(codigo: str, pagina: int | None) -> str:
    """Texto de `motivo_revision` en lenguaje simple, con la página si se conoce. Nunca lleva valores."""
    texto = MOTIVOS[codigo]
    if pagina is None:
        return texto
    return f"Página {pagina}: {texto[0].lower()}{texto[1:]}"


class _SinDuenio(Exception):
    pass


AJENO = "trabajo_ajeno"


def _log(resultado: str, trabajo: TrabajoTomado) -> None:
    log.info(
        "ingesta trabajo=%s version=%s intento=%s",
        trabajo.id,
        trabajo.ref_id,
        trabajo.intentos,
        extra={"evento": "worker.ingesta", "componente": "worker", "resultado": resultado},
    )


# ---------------------------------------------------------------------------- transacciones
def _bloquear_version(s: Session, version_id: uuid.UUID) -> DocumentoVersion | None:
    return s.scalars(
        select(DocumentoVersion).where(DocumentoVersion.id == version_id).with_for_update()
    ).one_or_none()


def _set_version(s: Session, version_id: uuid.UUID, desde: EstadoVersion, **valores: object) -> bool:
    filas = s.execute(
        update(DocumentoVersion)
        .where(DocumentoVersion.id == version_id, DocumentoVersion.estado == desde)
        .values(modificado_en=func.now(), **valores)
        .execution_options(synchronize_session=False)
    ).rowcount  # type: ignore[attr-defined]
    return filas == 1


def _auditar(
    s: Session,
    version_id: uuid.UUID,
    estado: EstadoVersion,
    codigo: str | list[str] | None,
    cantidad: int | None = None,
) -> None:
    detalle: dict[str, object] = {"estado": estado.value, "motivo_codigo": codigo}
    if cantidad is not None:
        detalle["cantidad"] = cantidad
    registrar(
        s,
        accion=Accion.VERSION_PROCESADA,
        usuario_id=None,
        entidad="documento_version",
        entidad_id=version_id,
        detalle=detalle,
    )


def _a_revision(
    s: Session,
    t: TrabajoTomado,
    desde: EstadoVersion,
    codigo: str,
    metadatos: dict[str, object] | None = None,
    motivo_texto: str | None = None,
) -> bool:
    """Versión → `PARA_REVISION` con motivo + auditoría (misma transacción). `False` si no estaba en `desde`."""
    valores: dict[str, object] = {
        "estado": EstadoVersion.PARA_REVISION,
        "motivo_revision": motivo_texto or MOTIVOS[codigo],
    }
    if metadatos is not None:
        valores["metadatos_ocr"] = metadatos
    if not _set_version(s, t.ref_id, desde, **valores):
        return False
    _auditar(s, t.ref_id, EstadoVersion.PARA_REVISION, codigo)
    return True


def _cerrar_por_cambio(s: Session, t: TrabajoTomado, version: DocumentoVersion | None) -> str:
    """La versión dejó de estar `PROCESANDO` por otro camino. Si quedó resuelta (archivada, indexada,
    en revisión) el trabajo termina OK; si volvió a `CARGADA`, el trabajo **no** se cierra: se
    reintenta (o, sin intentos, la versión va a `PARA_REVISION`) para que no quede huérfana."""
    if version is None or version.estado is not EstadoVersion.CARGADA:
        cola.marcar_ok(s, t.id, intentos=t.intentos)
        return "cambio_concurrente"
    if cola.marcar_error(
        s, t.id, "La versión cambió durante el procesamiento.", reintentable=True, intentos=t.intentos
    ):
        return "reintento"
    _a_revision(s, t, EstadoVersion.CARGADA, "AGOTADO_INTERRUMPIDO")
    return "agotado"


def _tx_iniciar(deps: DependenciasIngesta, t: TrabajoTomado) -> tuple[str, str] | str:
    """Devuelve `(formato, ruta_archivo)` si hay que procesar, o el código de resultado si no."""
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        version = _bloquear_version(s, t.ref_id)
        if version is None:
            cola.marcar_error(s, t.id, "La versión no existe.", reintentable=False, intentos=t.intentos)
            return "version_inexistente"
        if version.estado in ESTADOS_SALTEADOS:
            cola.marcar_ok(s, t.id, intentos=t.intentos)
            return "salteada"
        if version.estado in ESTADOS_YA_PROCESADOS:
            cola.marcar_ok(s, t.id, intentos=t.intentos)
            return "ya_procesada"
        if t.intentos > cola.MAX_INTENTOS:  # reencolado por recuperar_colgados con intentos agotados
            _a_revision(s, t, version.estado, "AGOTADO_INTERRUMPIDO")
            cola.marcar_error(s, t.id, "Intentos agotados.", reintentable=False, intentos=t.intentos)
            return "agotado"
        _set_version(s, t.ref_id, version.estado, estado=EstadoVersion.PROCESANDO, motivo_revision=None)
        return version.formato, version.ruta_archivo


def _tx_para_revision(
    deps: DependenciasIngesta,
    t: TrabajoTomado,
    codigo: str,
    metadatos: dict[str, object] | None = None,
    motivo_texto: str | None = None,
) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        version = _bloquear_version(s, t.ref_id)
        if not _a_revision(s, t, EstadoVersion.PROCESANDO, codigo, metadatos, motivo_texto):
            return _cerrar_por_cambio(s, t, version)
        cola.marcar_ok(s, t.id, intentos=t.intentos)
        return "para_revision"


def _tx_falla_transitoria(
    deps: DependenciasIngesta, t: TrabajoTomado, error: str, codigo_agotado: str
) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        version = _bloquear_version(s, t.ref_id)
        if version is None or version.estado is not EstadoVersion.PROCESANDO:
            return _cerrar_por_cambio(s, t, version)
        if cola.marcar_error(s, t.id, error, reintentable=True, intentos=t.intentos):
            _set_version(s, t.ref_id, EstadoVersion.PROCESANDO, estado=EstadoVersion.CARGADA)
            return "reintento"
        _a_revision(s, t, EstadoVersion.PROCESANDO, codigo_agotado)
        return "agotado"


def _tx_devolver(deps: DependenciasIngesta, t: TrabajoTomado) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        version = _bloquear_version(s, t.ref_id)
        if version is None or version.estado is not EstadoVersion.PROCESANDO:
            return _cerrar_por_cambio(s, t, version)
        _set_version(s, t.ref_id, EstadoVersion.PROCESANDO, estado=EstadoVersion.CARGADA)
        cola.devolver(
            s,
            t.id,
            deps.espera_circuito_s,
            "Servicio de IA suspendido (circuito abierto).",
            intentos=t.intentos,
        )
        return "circuito_abierto"


def _tx_guardar(
    deps: DependenciasIngesta,
    t: TrabajoTomado,
    fragmentos: Sequence[tuple[FragmentoTexto, str, str | None, list[float]]],
    extraido: TextoExtraido,
    residuales: Counter[str] | None = None,
) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        version = _bloquear_version(s, t.ref_id)
        if version is None or version.estado is not EstadoVersion.PROCESANDO:
            return _cerrar_por_cambio(s, t, version)
        s.execute(delete(Fragmento).where(Fragmento.version_id == t.ref_id))
        s.add_all(
            Fragmento(
                version_id=t.ref_id,
                orden=f.orden,
                pagina=f.pagina,
                titulo_seccion=titulo_anon,
                texto=texto_anon,
                embedding=vector,
                modelo_embedding=deps.modelo_embedding,
            )
            for f, texto_anon, titulo_anon, vector in fragmentos
        )
        s.flush()
        _set_version(
            s,
            t.ref_id,
            EstadoVersion.PROCESANDO,
            estado=EstadoVersion.INDEXADA,
            motivo_revision=None,
            metadatos_ocr=extraido.metadatos(),
        )
        motivos = sorted(residuales) if residuales else None
        _auditar(s, t.ref_id, EstadoVersion.INDEXADA, motivos, len(fragmentos))
        cola.marcar_ok(s, t.id, intentos=t.intentos)
        return "indexada"


def _latido(deps: DependenciasIngesta, t: TrabajoTomado) -> None:
    """Renueva el lease del trabajo (transacción corta, nunca durante una llamada a la IA)."""
    with deps.sesiones.begin() as s:
        if not cola.latido(s, t.id, t.intentos):
            raise _SinDuenio


# ---------------------------------------------------------------------------- pipeline
def _anonimizar_texto(
    deps: DependenciasIngesta, texto: str, pagina: int | None, residuales: Counter[str]
) -> str:
    """Modo entrada (ADR-018): los motivos residuales se cuentan en `residuales` y no bloquean.
    Bloquean `TEXTO_EXCEDIDO`, un resultado vacío y `completo=False` sin motivos informados."""
    resultado = deps.anonimizar(texto, "entrada")
    motivos = tuple(getattr(resultado, "motivos", ()) or ())
    if MOTIVO_TEXTO_EXCEDIDO in motivos:
        raise _AnonimizacionIncompleta(MOTIVO_TEXTO_EXCEDIDO, pagina)
    if not resultado.texto.strip() or (not resultado.completo and not motivos):
        raise _AnonimizacionIncompleta("ANONIMIZACION_INCOMPLETA", pagina)
    residuales.update(m for m in motivos if m not in MOTIVOS_BLOQUEANTES)
    return resultado.texto


def _anonimizar(
    deps: DependenciasIngesta, fragmentos: list[FragmentoTexto]
) -> tuple[list[str], list[str | None], Counter[str]]:
    """Textos y títulos anonimizados (primero todos los textos, después cada título distinto una vez) y
    la cuenta de tramos con cada motivo residual (solo códigos y cantidades)."""
    residuales: Counter[str] = Counter()
    textos = [_anonimizar_texto(deps, f.texto, f.pagina, residuales) for f in fragmentos]
    titulos: dict[str, str] = {}
    for f in fragmentos:
        if f.titulo_seccion is not None and f.titulo_seccion not in titulos:
            titulos[f.titulo_seccion] = _anonimizar_texto(deps, f.titulo_seccion, f.pagina, residuales)
    titulos_anon = [None if f.titulo_seccion is None else titulos[f.titulo_seccion] for f in fragmentos]
    return textos, titulos_anon, residuales


def _log_residuales(t: TrabajoTomado, residuales: Counter[str]) -> None:
    """Solo códigos y cantidades de tramos: nunca el texto ni los valores (ADR-018)."""
    if not residuales:
        return
    log.info(
        "ingesta trabajo=%s version=%s anonimizacion_residual=%s",
        t.id,
        t.ref_id,
        ",".join(f"{codigo}:{n}" for codigo, n in sorted(residuales.items())),
        extra={"evento": "worker.ingesta", "componente": "worker", "resultado": "anonimizacion_residual"},
    )


async def _embeddings(deps: DependenciasIngesta, t: TrabajoTomado, textos: list[str]) -> list[list[float]]:
    vectores: list[list[float]] = []
    lote_max = max(1, deps.lote_embeddings)
    for i in range(0, len(textos), lote_max):
        _latido(deps, t)
        lote = textos[i : i + lote_max]
        resultado = await deps.embeddings(lote)
        if len(resultado) != len(lote):
            raise IAError("El servicio de IA devolvió una cantidad de vectores inesperada.")
        vectores.extend(resultado)
    return vectores


async def procesar(t: TrabajoTomado, deps: DependenciasIngesta) -> str:
    """Procesa un trabajo `INGESTA_DOCUMENTO` ya tomado (`EN_PROCESO`). Devuelve un código de resultado."""
    inicio = _tx_iniciar(deps, t)
    if isinstance(inicio, str):
        _log(inicio, t)
        return inicio
    formato, ruta_archivo = inicio

    try:
        codigo: str | None = None
        extraido: TextoExtraido | None = None
        try:
            extraido = await extraer_con_tope(
                ruta_absoluta(ruta_archivo, deps.archivos_dir),
                formato,
                timeout_s=deps.timeout_extraccion_s,
                max_paginas=deps.max_paginas_pdf,
            )
        except (ArchivoNoDisponible, ValueError):
            codigo = "SIN_ARCHIVO"
        except ExtraccionExcedida:
            codigo = "EXTRACCION_EXCEDIDA"
        except DemasiadasPaginas:
            codigo = "DEMASIADAS_PAGINAS"
        except ExtraccionFallida:
            codigo = "ILEGIBLE"

        fragmentos: list[FragmentoTexto] = []
        if extraido is not None:
            codigo = codigo_ex09(extraido)
            if codigo is None:
                fragmentos = fragmentar(extraido.paginas)
                if not fragmentos:
                    codigo = "SIN_FRAGMENTOS"
        if codigo is not None:
            resultado = _tx_para_revision(deps, t, codigo, extraido.metadatos() if extraido else None)
            _log(resultado, t)
            return resultado
        assert extraido is not None

        _latido(deps, t)
        try:
            textos, titulos, residuales = _anonimizar(deps, fragmentos)
        except _AnonimizacionIncompleta as exc:
            resultado = _tx_para_revision(
                deps, t, exc.codigo, extraido.metadatos(), motivo_con_pagina(exc.codigo, exc.pagina)
            )
            _log(resultado, t)
            return resultado
        _log_residuales(t, residuales)

        vectores = await _embeddings(deps, t, textos)
    except _SinDuenio:
        _log(AJENO, t)
        return AJENO
    except IACircuitoAbierto:
        resultado = _tx_devolver(deps, t)
        _log(resultado, t)
        return resultado
    except IAError as exc:
        agotado = "AGOTADO_TIMEOUT" if isinstance(exc, IATimeout) else "AGOTADO_IA"
        resultado = _tx_falla_transitoria(deps, t, f"IA: {type(exc).__name__}", agotado)
        _log(resultado, t)
        return resultado
    except Exception as exc:  # noqa: BLE001 — cualquier otra falla: la versión no queda PROCESANDO
        log.error(
            "ingesta error inesperado trabajo=%s tipo=%s",
            t.id,
            type(exc).__name__,
            extra={"evento": "worker.ingesta", "componente": "worker", "resultado": "error"},
        )
        resultado = _tx_falla_transitoria(deps, t, f"Error inesperado: {type(exc).__name__}", "AGOTADO_ERROR")
        _log(resultado, t)
        return resultado

    filas = list(zip(fragmentos, textos, titulos, vectores, strict=True))
    resultado = _tx_guardar(deps, t, filas, extraido, residuales)
    _log(resultado, t)
    return resultado
