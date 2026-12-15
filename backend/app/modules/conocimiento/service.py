"""Servicio de `conocimiento` (docs/04, docs/06 "Aprendizaje").

T-21 **propone** casos: `proponer(...)` inserta en `PENDIENTE_APROBACION`, con autor, y siempre con
texto anonimizado.

T-23 (HU-06, RF-13/14, CU-04, CP-07, CP-10): bandeja (`listar`), detalle (`obtener`), `aprobar` y
`rechazar`, y las funciones que usa el worker de indexación (`para_indexar`, `guardar_indice`) y el
asistente (`origen_de_casos`).

- PERMISOS (docs/07): SUPERVISOR y REFERENTE. El router filtra con `require_perfil`; acá se repite el
  control (defensa en profundidad): otro perfil → 403 `SIN_PERMISO` + `ACCESO_DENEGADO`.
- SEGREGACIÓN DE FUNCIONES (principio 8, CP-10): quien propuso el caso (`autor_id`) o redactó la
  respuesta de origen no puede aprobarlo **ni rechazarlo** (matriz: "salvo propias") → 403
  `SEGREGACION_FUNCIONES` + `ACCESO_DENEGADO` (`recurso=conocimiento`,
  `motivo_codigo=AUTOR_IGUAL_APROBADOR`), confirmado aunque la acción no ocurra. Respaldo en la base:
  `CHECK (aprobador_id <> autor_id)` y la misma condición en el `UPDATE`.
- MÁQUINA DE ESTADOS: `TRANSICIONES` (estados de docs/04). Fuera de la tabla → 409 `TRANSICION_INVALIDA`.
- CONCURRENCIA: `UPDATE ... WHERE id AND estado = 'PENDIENTE_APROBACION'` (docs/04 "Aprobación
  concurrente"); 0 filas → 409 `CONFLICTO_CONCURRENTE`. `conocimiento` no tiene columna `version`: el
  estado es la guarda (el único cambio posible de un caso pendiente es aprobarlo o rechazarlo).
- APROBAR: `APROBADA` + `aprobador_id` + `fecha_aprobacion` y encola `INDEXAR_CONOCIMIENTO` en la misma
  transacción (docs/06 "Aprendizaje"); el worker calcula el embedding y marca `indexado`. Solo
  `APROBADA AND indexado` se recupera como `[C#]` (recuperador).
- RECHAZAR: `RECHAZADA` + `motivo_rechazo` **anonimizado** (`anonimizar(motivo, "entrada")`, se guarda con
  marcadores; si no queda completo → 422 `MOTIVO_CON_DATOS_PERSONALES`, falla cerrada, sin eco). Quién y cuándo rechazó quedan en `aprobador_id` y
  `fecha_aprobacion` (la columna guarda al **revisor**; así el CHECK de segregación cubre también el
  rechazo). Un caso rechazado nunca se indexa ni se recupera.

PRIVACIDAD (principio 3): lo que entra a `conocimiento` termina en prompts y embeddings, así que este
servicio no confía en el llamador y **re-anonimiza** la pregunta y la respuesta (modo salida, contra el
texto original de la consulta, para atrapar entidades que reaparecen). Si cualquiera de las dos no queda
completa, no se crea el caso y se devuelve `None` (falla cerrada): el llamador lo informa. Nunca se loguea
ni se audita texto; solo códigos.

AUDITORÍA: `CONOCIMIENTO_PROPUESTO` en la transacción del llamador (sin commit).
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError, Conflicto, NoEncontrado
from app.modules.anonimizacion.service import anonimizar
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.service import AuditoriaInvalida, registrar, validar_detalle
from app.modules.conocimiento.models import Conocimiento, EstadoConocimiento
from app.modules.conocimiento.schemas import CasoConocimiento, PaginaConocimiento, UsuarioResumen
from app.modules.seguridad.schemas import UsuarioAutenticado
from app.modules.seguridad.service import nombres_de_usuarios

log = logging.getLogger("aima.conocimiento")

EC = EstadoConocimiento
TRANSICIONES: dict[EstadoConocimiento, frozenset[EstadoConocimiento]] = {
    EC.PROPUESTA: frozenset({EC.PENDIENTE_APROBACION}),
    EC.PENDIENTE_APROBACION: frozenset({EC.APROBADA, EC.RECHAZADA, EC.DADA_DE_BAJA}),
    EC.APROBADA: frozenset({EC.DADA_DE_BAJA}),
    EC.RECHAZADA: frozenset(),
    EC.DADA_DE_BAJA: frozenset(),
}
PERFILES_REVISORES = frozenset({"SUPERVISOR", "REFERENTE"})
TIPO_TRABAJO_INDEXAR = "INDEXAR_CONOCIMIENTO"
MOTIVO_SEGREGACION = "AUTOR_IGUAL_APROBADOR"
MENSAJE_NO_ENCONTRADO = "El caso de conocimiento no existe."


@dataclass(frozen=True, slots=True)
class Propuesta:
    """Resultado de `proponer`: `id` es `None` si no se creó el caso (`motivos`: códigos de anonimización)."""

    id: uuid.UUID | None
    motivos: tuple[str, ...] = ()


def proponer(
    session: Session,
    *,
    respuesta_id: uuid.UUID,
    modulo_id: int,
    pregunta: str,
    respuesta: str,
    autor_id: uuid.UUID,
    texto_original: str | None,
    codigo_origen: str,
) -> Propuesta:
    """Crea el caso en `PENDIENTE_APROBACION` con texto re-anonimizado. Sin commit.

    - `pregunta`: el `texto_anonimizado` de la consulta; `respuesta`: el texto final del operador.
    - `texto_original`: original de la consulta, solo para detectar reapariciones (nunca se guarda acá).
    - `codigo_origen`: origen de la respuesta (`CORREGIDA`, `MANUAL`, `NIVEL_2`), solo para la auditoría.
    - Si la anonimización de alguno no queda completa → `Propuesta(None, motivos)`, sin insertar nada.
    """
    p = anonimizar(pregunta, "salida", texto_original=texto_original)
    r = anonimizar(respuesta, "salida", texto_original=texto_original)
    if not (p.completo and r.completo and p.texto.strip() and r.texto.strip()):
        return Propuesta(None, tuple(dict.fromkeys([*p.motivos, *r.motivos])))
    caso = Conocimiento(
        respuesta_id=respuesta_id,
        modulo_id=modulo_id,
        pregunta_anonimizada=p.texto,
        respuesta=r.texto,
        autor_id=autor_id,
        estado=EstadoConocimiento.PENDIENTE_APROBACION,
        creado_por=autor_id,
    )
    session.add(caso)
    session.flush()
    registrar(
        session,
        accion=Accion.CONOCIMIENTO_PROPUESTO,
        usuario_id=autor_id,
        entidad="conocimiento",
        entidad_id=caso.id,
        detalle={
            "estado": EstadoConocimiento.PENDIENTE_APROBACION.value,
            "codigo": codigo_origen,
            "cantidad": sum(r.cantidades.values()),
        },
    )
    return Propuesta(caso.id)


def estado_por_respuesta(session: Session, respuesta_id: uuid.UUID) -> str | None:
    """Estado del caso de conocimiento nacido de esa respuesta final, o `None` si no hay."""
    estado = session.scalar(select(Conocimiento.estado).where(Conocimiento.respuesta_id == respuesta_id))
    return None if estado is None else str(estado.value if hasattr(estado, "value") else estado)


def dar_de_baja_por_respuesta(session: Session, respuesta_id: uuid.UUID, *, usuario_id: uuid.UUID) -> bool:
    """La respuesta no resolvió el problema: su caso deja de poder aprobarse o recuperarse. **Sin commit.**
    `PENDIENTE_APROBACION` o `APROBADA` → `DADA_DE_BAJA`; `False` si no había caso en esos estados."""
    fila = session.execute(
        select(Conocimiento.id, Conocimiento.estado)
        .where(
            Conocimiento.respuesta_id == respuesta_id,
            Conocimiento.estado.in_((EC.PENDIENTE_APROBACION, EC.APROBADA)),
        )
        .with_for_update()
    ).one_or_none()
    if fila is None:
        return False
    session.execute(
        update(Conocimiento)
        .where(Conocimiento.id == fila.id)
        .values(estado=EC.DADA_DE_BAJA, indexado=False, modificado_por=usuario_id, modificado_en=func.now())
        .execution_options(synchronize_session=False)
    )
    registrar(
        session,
        accion=Accion.CONOCIMIENTO_DADO_DE_BAJA,
        usuario_id=usuario_id,
        entidad="conocimiento",
        entidad_id=fila.id,
        detalle={
            "estado_anterior": fila.estado.value,
            "estado_nuevo": EC.DADA_DE_BAJA.value,
            "motivo_codigo": "NO_RESOLVIO",
        },
    )
    return True


# ============================================================================ T-23: bandeja y revisión
@dataclass(frozen=True, slots=True)
class ContextoPedido:
    """Datos del pedido HTTP que se auditan ante un acceso denegado (sin cuerpo ni query)."""

    metodo: str
    ruta: str
    ip: str | None = None


def transicion_valida(origen: EstadoConocimiento, destino: EstadoConocimiento) -> bool:
    return destino in TRANSICIONES.get(origen, frozenset())


def _consultas() -> Any:
    # Import diferido: `consultas.service` importa este módulo (proponer, estado_por_respuesta).
    from app.modules.consultas import service as consultas

    return consultas


def _denegar(
    session: Session,
    usuario: UsuarioAutenticado,
    contexto: ContextoPedido,
    caso_id: uuid.UUID | None,
    *,
    motivo_codigo: str | None,
) -> None:
    """Descarta lo pendiente, audita `ACCESO_DENEGADO` en su propia transacción y confirma."""
    session.rollback()
    detalle: dict[str, Any] = {
        "perfil": usuario.perfil_codigo,
        "perfil_requerido": sorted(PERFILES_REVISORES),
        "recurso": "conocimiento",
        "metodo": contexto.metodo,
        "ruta": contexto.ruta,
    }
    if motivo_codigo is not None:
        detalle["motivo_codigo"] = motivo_codigo
    try:
        validar_detalle(detalle)
    except AuditoriaInvalida:
        detalle.pop("ruta")  # una ruta con caracteres raros no debe impedir auditar el intento
    try:
        registrar(
            session,
            accion=Accion.ACCESO_DENEGADO,
            usuario_id=usuario.id,
            entidad="conocimiento",
            entidad_id=caso_id,
            detalle=detalle,
            ip=contexto.ip,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise


def _verificar_perfil(
    session: Session, usuario: UsuarioAutenticado, contexto: ContextoPedido, caso_id: uuid.UUID | None
) -> None:
    if usuario.perfil_codigo not in PERFILES_REVISORES:
        _denegar(session, usuario, contexto, caso_id, motivo_codigo=None)
        raise AppError("SIN_PERMISO", "No tenés permiso para realizar esta acción.", 403)


def _casos(session: Session, filas: Sequence[Conocimiento], usuario_id: uuid.UUID) -> list[CasoConocimiento]:
    origenes = _consultas().origen_de_respuestas(session, {c.respuesta_id for c in filas})
    nombres = nombres_de_usuarios(
        session, {c.autor_id for c in filas} | {c.aprobador_id for c in filas if c.aprobador_id}
    )
    items: list[CasoConocimiento] = []
    for c in filas:
        o = origenes.get(c.respuesta_id)
        propia = usuario_id == c.autor_id or (o is not None and o.operador_id == usuario_id)
        items.append(
            CasoConocimiento(
                id=c.id,
                estado=c.estado,
                modulo_id=c.modulo_id,
                pregunta_anonimizada=c.pregunta_anonimizada,
                respuesta=c.respuesta,
                consulta_numero=o.consulta_numero if o else None,
                origen=o.origen if o else None,
                marca_codigo=o.marca_codigo if o else None,
                autor=UsuarioResumen(id=c.autor_id, nombre=nombres.get(c.autor_id)),
                es_propia=propia,
                revisor=UsuarioResumen(id=c.aprobador_id, nombre=nombres.get(c.aprobador_id))
                if c.aprobador_id
                else None,
                fecha_revision=c.fecha_aprobacion,
                motivo_rechazo=c.motivo_rechazo,
                indexado=bool(c.indexado) and c.estado == EC.APROBADA,
                creado_en=c.creado_en,
            )
        )
    return items


def listar(
    session: Session,
    usuario: UsuarioAutenticado,
    contexto: ContextoPedido,
    *,
    estado: EstadoConocimiento = EC.PENDIENTE_APROBACION,
    pagina: int = 1,
    tamano: int = 20,
) -> PaginaConocimiento:
    """Bandeja de aprobación (`GET /bandejas/aprobacion`). Incluye los casos propios marcados con
    `es_propia` (docs/08: se muestran deshabilitados). Pendientes: el más viejo primero (cola de
    trabajo); el resto de los estados: el más reciente primero."""
    _verificar_perfil(session, usuario, contexto, None)
    condicion = Conocimiento.estado == estado
    total = session.scalar(select(func.count()).select_from(Conocimiento).where(condicion)) or 0
    orden = (
        (Conocimiento.creado_en.asc(), Conocimiento.id)
        if estado == EC.PENDIENTE_APROBACION
        else (Conocimiento.creado_en.desc(), Conocimiento.id)
    )
    filas = session.scalars(
        select(Conocimiento).where(condicion).order_by(*orden).limit(tamano).offset((pagina - 1) * tamano)
    ).all()
    return PaginaConocimiento(
        items=_casos(session, filas, usuario.id), total=total, pagina=pagina, tamano=tamano
    )


def _cargar(session: Session, caso_id: uuid.UUID) -> Conocimiento:
    caso = session.get(Conocimiento, caso_id, populate_existing=True)
    if caso is None:
        raise NoEncontrado(MENSAJE_NO_ENCONTRADO)
    return caso


def obtener(
    session: Session, caso_id: uuid.UUID, usuario: UsuarioAutenticado, contexto: ContextoPedido
) -> CasoConocimiento:
    """Detalle (`GET /conocimiento/{id}`). Inexistente → 404."""
    _verificar_perfil(session, usuario, contexto, caso_id)
    return _casos(session, [_cargar(session, caso_id)], usuario.id)[0]


@dataclass(frozen=True, slots=True)
class _Lectura:
    estado: EstadoConocimiento
    autor_id: uuid.UUID
    respuesta_id: uuid.UUID


def _leer(session: Session, caso_id: uuid.UUID) -> _Lectura | None:
    fila = session.execute(
        select(Conocimiento.estado, Conocimiento.autor_id, Conocimiento.respuesta_id).where(
            Conocimiento.id == caso_id
        )
    ).one_or_none()
    return None if fila is None else _Lectura(fila.estado, fila.autor_id, fila.respuesta_id)


def _es_propio(session: Session, lectura: _Lectura, usuario_id: uuid.UUID) -> bool:
    if lectura.autor_id == usuario_id:
        return True
    origen = _consultas().origen_de_respuestas(session, {lectura.respuesta_id}).get(lectura.respuesta_id)
    return origen is not None and origen.operador_id == usuario_id


def _revisar(
    session: Session,
    caso_id: uuid.UUID,
    usuario: UsuarioAutenticado,
    contexto: ContextoPedido,
    destino: EstadoConocimiento,
    motivo: str | None = None,
) -> CasoConocimiento:
    """Aprobar o rechazar: perfil → existencia → segregación → transición → `UPDATE` condicionado →
    (encolado) → auditoría → un solo commit."""
    _verificar_perfil(session, usuario, contexto, caso_id)
    lectura = _leer(session, caso_id)
    if lectura is None:
        raise NoEncontrado(MENSAJE_NO_ENCONTRADO)
    if _es_propio(session, lectura, usuario.id):
        _denegar(session, usuario, contexto, caso_id, motivo_codigo=MOTIVO_SEGREGACION)
        raise AppError(
            "SEGREGACION_FUNCIONES",
            "No podés aprobar ni rechazar un caso que propusiste vos. Lo tiene que revisar otra persona.",
            403,
        )
    if not transicion_valida(lectura.estado, destino):
        raise Conflicto(
            "TRANSICION_INVALIDA",
            "El caso ya fue revisado o no admite ese cambio en su estado actual.",
            campo="estado",
        )
    valores: dict[str, Any] = {
        "estado": destino,
        "aprobador_id": usuario.id,
        "fecha_aprobacion": func.now(),
        "modificado_por": usuario.id,
        "modificado_en": func.now(),
    }
    if destino == EC.RECHAZADA:
        valores["motivo_rechazo"] = motivo
    try:
        resultado = session.execute(
            update(Conocimiento)
            .where(
                Conocimiento.id == caso_id,
                Conocimiento.estado == lectura.estado,
                Conocimiento.autor_id != usuario.id,
            )
            .values(**valores)
            .execution_options(synchronize_session=False)
        )
        if resultado.rowcount != 1:  # type: ignore[attr-defined]
            raise Conflicto(
                "CONFLICTO_CONCURRENTE",
                "Otra persona revisó este caso mientras lo estabas viendo. Actualizá la bandeja.",
            )
        detalle: dict[str, Any] = {"estado_anterior": lectura.estado.value, "estado_nuevo": destino.value}
        if destino == EC.APROBADA:
            from app.workers.cola import encolar

            encolar(session, TIPO_TRABAJO_INDEXAR, caso_id, creado_por=usuario.id)
            accion = Accion.CONOCIMIENTO_APROBADO
        else:
            detalle["cantidad"] = len(motivo or "")
            accion = Accion.CONOCIMIENTO_RECHAZADO
        registrar(
            session,
            accion=accion,
            usuario_id=usuario.id,
            entidad="conocimiento",
            entidad_id=caso_id,
            valor_anterior={"estado": lectura.estado.value},
            detalle=detalle,
            ip=contexto.ip,
        )
        session.commit()
    except Exception:
        session.rollback()
        raise
    log.info("caso de conocimiento revisado", extra={"evento": f"conocimiento.{destino.value.lower()}"})
    return obtener(session, caso_id, usuario, contexto)


def aprobar(
    session: Session, caso_id: uuid.UUID, usuario: UsuarioAutenticado, contexto: ContextoPedido
) -> CasoConocimiento:
    """`POST /conocimiento/{id}/aprobar`: `APROBADA` y encola `INDEXAR_CONOCIMIENTO` (misma transacción)."""
    return _revisar(session, caso_id, usuario, contexto, EC.APROBADA)


def rechazar(
    session: Session,
    caso_id: uuid.UUID,
    usuario: UsuarioAutenticado,
    contexto: ContextoPedido,
    motivo: str,
) -> CasoConocimiento:
    """`POST /conocimiento/{id}/rechazar` con motivo obligatorio (el router ya lo validó)."""
    if not motivo.strip():
        raise AppError("DATOS_INVALIDOS", "El motivo del rechazo es obligatorio.", 422, campo="motivo")
    anon = anonimizar(motivo.strip(), "entrada")
    if not anon.completo or not anon.texto.strip():
        # Falla cerrada: no se guarda un motivo con datos personales que no se pudieron anonimizar.
        raise AppError(
            "MOTIVO_CON_DATOS_PERSONALES",
            "El motivo parece tener datos personales que no se pudieron anonimizar. "
            "Escribilo sin datos del afiliado.",
            422,
            campo="motivo",
        )
    return _revisar(session, caso_id, usuario, contexto, EC.RECHAZADA, anon.texto.strip())


# ============================================================================ para el worker y el asistente
@dataclass(frozen=True, slots=True)
class CasoParaIndexar:
    estado: EstadoConocimiento
    indexado: bool
    pregunta_anonimizada: str


def para_indexar(session: Session, caso_id: uuid.UUID) -> CasoParaIndexar | None:
    """Lo que necesita el worker `INDEXAR_CONOCIMIENTO` (bloquea la fila hasta el fin de la transacción).
    `None` si el caso no existe."""
    fila = session.execute(
        select(Conocimiento.estado, Conocimiento.indexado, Conocimiento.pregunta_anonimizada)
        .where(Conocimiento.id == caso_id)
        .with_for_update()
    ).one_or_none()
    if fila is None:
        return None
    return CasoParaIndexar(fila.estado, bool(fila.indexado), fila.pregunta_anonimizada)


def guardar_indice(
    session: Session, caso_id: uuid.UUID, embedding: Sequence[float], modelo_embedding: str
) -> bool:
    """Guarda el embedding y marca `indexado` solo si el caso sigue `APROBADA`. Audita
    `CONOCIMIENTO_INDEXADO` (acción del sistema) en la misma transacción. Sin commit.
    `False` si el caso ya no está aprobado (no toca nada)."""
    resultado = session.execute(
        update(Conocimiento)
        .where(Conocimiento.id == caso_id, Conocimiento.estado == EC.APROBADA)
        .values(
            embedding=list(embedding),
            modelo_embedding=modelo_embedding,
            indexado=True,
            modificado_en=func.now(),
        )
        .execution_options(synchronize_session=False)
    )
    if resultado.rowcount != 1:  # type: ignore[attr-defined]
        return False
    registrar(
        session,
        accion=Accion.CONOCIMIENTO_INDEXADO,
        usuario_id=None,
        entidad="conocimiento",
        entidad_id=caso_id,
        detalle={"estado": EC.APROBADA.value, "cantidad": len(embedding)},
    )
    return True


def origen_de_casos(session: Session, caso_ids: set[uuid.UUID]) -> dict[uuid.UUID, tuple[int | None, str]]:
    """Para el asistente (`[C#]`): `caso_id` → (número de la consulta de origen, pregunta anonimizada)."""
    if not caso_ids:
        return {}
    filas = session.execute(
        select(Conocimiento.id, Conocimiento.respuesta_id, Conocimiento.pregunta_anonimizada).where(
            Conocimiento.id.in_(caso_ids)
        )
    ).all()
    origenes = _consultas().origen_de_respuestas(session, {f.respuesta_id for f in filas})
    return {
        f.id: (
            origenes[f.respuesta_id].consulta_numero if f.respuesta_id in origenes else None,
            f.pregunta_anonimizada,
        )
        for f in filas
    }
