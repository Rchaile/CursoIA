"""Servicio de `conocimiento` (docs/04, docs/06 "Aprendizaje").

T-21 solo **propone** casos: `proponer(...)` inserta en `PENDIENTE_APROBACION`, con autor, y siempre con
texto anonimizado. La bandeja, la aprobación (autor ≠ aprobador) y la indexación son de T-23.

PRIVACIDAD (principio 3): lo que entra a `conocimiento` termina en prompts y embeddings, así que este
servicio no confía en el llamador y **re-anonimiza** la pregunta y la respuesta (modo salida, contra el
texto original de la consulta, para atrapar entidades que reaparecen). Si cualquiera de las dos no queda
completa, no se crea el caso y se devuelve `None` (falla cerrada): el llamador lo informa. Nunca se loguea
ni se audita texto; solo códigos.

AUDITORÍA: `CONOCIMIENTO_PROPUESTO` en la transacción del llamador (sin commit).
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.anonimizacion.service import anonimizar
from app.modules.auditoria.acciones import Accion
from app.modules.auditoria.service import registrar
from app.modules.conocimiento.models import Conocimiento, EstadoConocimiento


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
