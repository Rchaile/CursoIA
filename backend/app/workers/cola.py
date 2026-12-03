"""Cola de trabajos en PostgreSQL (ADR-005, docs/03, docs/04, docs/05 "Contratos internos").

Ciclo de vida de un trabajo (`estado_trabajo`):

    PENDIENTE --tomar_siguiente--> EN_PROCESO --marcar_ok--> OK
        ^                              |
        |  marcar_error (reintentable, |--marcar_error (agotado o definitivo)--> ERROR
        |  intentos < MAX_INTENTOS)    |
        +------------------------------+
        +---- devolver (sin consumir intento) / recuperar_colgados (lease vencido)

Reglas:
- Ninguna función hace commit: todas corren en la transacción del llamador. Así `encolar` queda en
  la misma transacción que la acción que lo origina (docs/06 paso 1) y el cambio de estado del trabajo
  queda en la misma transacción que el resultado del handler (versión `INDEXADA`, `PARA_REVISION`...).
- `tomar_siguiente` usa `FOR UPDATE SKIP LOCKED`: dos workers nunca toman el mismo trabajo. El
  llamador debe hacer commit enseguida para publicar `EN_PROCESO` y liberar el lock de fila.
- `intentos` se incrementa al tomar el trabajo, así un worker que muere a mitad de camino también
  consume un intento y un trabajo que siempre cuelga el proceso termina en `ERROR`.
- Máximo `MAX_INTENTOS` (3) intentos en total (docs/03 "reintento idempotente hasta 3 veces",
  docs/06 paso 7). Backoff exponencial entre intentos: 60 s, 120 s (docs no fija valores).
- Dueño del trabajo: el par (`id`, `intentos` al tomarlo). `marcar_*`/`devolver` con `intentos`
  fallan con `TrabajoAjeno` si otro worker lo retomó; `latido` renueva el lease entre pasos largos.
- `ultimo_error` guarda solo mensajes propios, cortos y sin datos (nunca texto de documentos,
  nombres de archivo ni mensajes de excepciones de terceros).
"""

import uuid
from datetime import timedelta

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.orm import Session

from app.workers.models import TIPOS_TRABAJO, EstadoTrabajo, Trabajo

MAX_INTENTOS = 3
BACKOFF_BASE_S = 60
# Un trabajo EN_PROCESO sin novedades durante este plazo se considera colgado (worker caído).
LEASE_EN_PROCESO = timedelta(minutes=15)
LARGO_MAX_ERROR = 300
MENSAJE_RECUPERADO = "El worker no terminó el trabajo dentro del plazo; se reencoló."


def backoff_s(intentos: int) -> int:
    """Espera antes del próximo intento, según los intentos ya consumidos (1 → 60 s, 2 → 120 s...)."""
    return BACKOFF_BASE_S * 2 ** max(intentos - 1, 0)


def _recortar(error: str) -> str:
    return error[:LARGO_MAX_ERROR]


def encolar(
    session: Session,
    tipo: str,
    ref_id: uuid.UUID,
    *,
    creado_por: uuid.UUID | None = None,
) -> int:
    """Encola un trabajo en la transacción del llamador (sin commit) y devuelve su id.

    Idempotente: si ya hay un trabajo `PENDIENTE` del mismo tipo para el mismo `ref_id`, devuelve ese
    y no inserta otro (dos encolados en carrera pueden duplicar; el handler es idempotente igual).
    """
    if tipo not in TIPOS_TRABAJO:
        raise ValueError("Tipo de trabajo desconocido.")
    existente = session.scalar(
        select(Trabajo.id)
        .where(Trabajo.tipo == tipo, Trabajo.ref_id == ref_id, Trabajo.estado == EstadoTrabajo.PENDIENTE)
        .limit(1)
    )
    if existente is not None:
        return existente
    trabajo = Trabajo(tipo=tipo, ref_id=ref_id, creado_por=creado_por)
    session.add(trabajo)
    session.flush()
    return trabajo.id


def tomar_siguiente(session: Session, tipos: tuple[str, ...] | None = None) -> Trabajo | None:
    """Toma el próximo trabajo disponible (`FOR UPDATE SKIP LOCKED`) y lo deja `EN_PROCESO`.

    Orden: `disponible_desde`, `id` (FIFO respetando el backoff). Sin commit: el llamador confirma.
    `tipos` limita a los tipos que el worker sabe procesar (`None` = todos).
    """
    consulta = (
        select(Trabajo)
        .where(Trabajo.estado == EstadoTrabajo.PENDIENTE, Trabajo.disponible_desde <= func.now())
        .order_by(Trabajo.disponible_desde, Trabajo.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if tipos is not None:
        if not tipos:
            return None
        consulta = consulta.where(Trabajo.tipo.in_(tipos))
    trabajo = session.scalars(consulta).first()
    if trabajo is None:
        return None
    trabajo.estado = EstadoTrabajo.EN_PROCESO
    trabajo.intentos = trabajo.intentos + 1
    trabajo.modificado_en = func.now()  # type: ignore[assignment]
    session.flush()
    session.refresh(trabajo)
    return trabajo


class TrabajoAjeno(Exception):
    """El trabajo ya no pertenece a quien lo tomó (lease vencido y otro worker lo retomó)."""


def _filtro(trabajo_id: int, intentos: int | None) -> list[ColumnElement[bool]]:
    """Condición de dueño: el lease es el par (`id`, `intentos` al tomarlo) mientras siga `EN_PROCESO`.

    `recuperar_colgados` + un nuevo `tomar_siguiente` suben `intentos`, así que el worker anterior deja
    de ser dueño aunque siga vivo. `intentos=None` = sin control de dueño (uso administrativo/tests).
    """
    condiciones: list[ColumnElement[bool]] = [Trabajo.id == trabajo_id]
    if intentos is not None:
        condiciones += [Trabajo.estado == EstadoTrabajo.EN_PROCESO, Trabajo.intentos == intentos]
    return condiciones


def es_duenio(session: Session, trabajo_id: int, intentos: int) -> bool:
    """`True` si el trabajo sigue `EN_PROCESO` con esos `intentos`. Bloquea la fila hasta el fin de la
    transacción, así nadie lo recupera mientras el llamador escribe el resultado."""
    return (
        session.scalar(select(Trabajo.id).where(*_filtro(trabajo_id, intentos)).with_for_update()) is not None
    )


def latido(session: Session, trabajo_id: int, intentos: int) -> bool:
    """Renueva el lease (`modificado_en = now()`). `False` si el trabajo ya no es de este worker."""
    filas = session.execute(
        update(Trabajo)
        .where(*_filtro(trabajo_id, intentos))
        .values(modificado_en=func.now())
        .execution_options(synchronize_session=False)
    ).rowcount  # type: ignore[attr-defined]
    return filas == 1


def _actualizar(session: Session, trabajo_id: int, duenio: int | None, **valores: object) -> None:
    filas = session.execute(
        update(Trabajo)
        .where(*_filtro(trabajo_id, duenio))
        .values(modificado_en=func.now(), **valores)
        .execution_options(synchronize_session=False)
    ).rowcount  # type: ignore[attr-defined]
    if filas != 1:
        raise TrabajoAjeno("El trabajo ya no pertenece a este worker.")


def marcar_ok(session: Session, trabajo_id: int, *, intentos: int | None = None) -> None:
    """Trabajo terminado. Con `intentos`, solo si el llamador sigue siendo el dueño (si no, `TrabajoAjeno`)."""
    _actualizar(session, trabajo_id, intentos, estado=EstadoTrabajo.OK, ultimo_error=None)


def marcar_error(
    session: Session,
    trabajo_id: int,
    error: str,
    *,
    reintentable: bool = True,
    intentos: int | None = None,
) -> bool:
    """Registra la falla. Devuelve `True` si el trabajo vuelve a `PENDIENTE` para otro intento.

    Reintenta solo si `reintentable` y quedan intentos (`intentos < MAX_INTENTOS`); el próximo intento
    queda disponible después de `backoff_s(intentos)`. Si no, el trabajo pasa a `ERROR`.
    Con `intentos`, exige ser el dueño (`TrabajoAjeno` si no).
    """
    actuales = session.scalar(
        select(Trabajo.intentos).where(*_filtro(trabajo_id, intentos)).with_for_update()
    )
    if actuales is None:
        if intentos is not None:
            raise TrabajoAjeno("El trabajo ya no pertenece a este worker.")
        raise ValueError("El trabajo no existe.")
    reintenta = reintentable and actuales < MAX_INTENTOS
    valores: dict[str, object] = {"ultimo_error": _recortar(error)}
    if reintenta:
        valores["estado"] = EstadoTrabajo.PENDIENTE
        valores["disponible_desde"] = func.now() + timedelta(seconds=backoff_s(actuales))
    else:
        valores["estado"] = EstadoTrabajo.ERROR
    _actualizar(session, trabajo_id, intentos, **valores)
    return reintenta


def devolver(
    session: Session, trabajo_id: int, espera_s: float, motivo: str, *, intentos: int | None = None
) -> None:
    """Vuelve el trabajo a `PENDIENTE` sin consumir el intento (p. ej. circuito de IA abierto: no se
    llegó a intentar nada). Queda disponible después de `espera_s` segundos."""
    _actualizar(
        session,
        trabajo_id,
        intentos,
        estado=EstadoTrabajo.PENDIENTE,
        intentos=func.greatest(Trabajo.intentos - 1, 0),
        ultimo_error=_recortar(motivo),
        disponible_desde=func.now() + timedelta(seconds=espera_s),
    )


def recuperar_colgados(session: Session, lease: timedelta = LEASE_EN_PROCESO) -> list[int]:
    """Reencola los trabajos `EN_PROCESO` cuyo worker no dio señales durante `lease` (caída del proceso).

    No descuenta el intento ya consumido: si se agotaron, el handler lo detecta al volver a tomarlo
    (`intentos > MAX_INTENTOS`) y cierra el trabajo con su regla de negocio (p. ej. `PARA_REVISION`).
    Devuelve los ids reencolados.
    """
    filas = session.execute(
        update(Trabajo)
        .where(
            Trabajo.estado == EstadoTrabajo.EN_PROCESO,
            func.coalesce(Trabajo.modificado_en, Trabajo.creado_en) < func.now() - lease,
        )
        .values(
            estado=EstadoTrabajo.PENDIENTE,
            ultimo_error=MENSAJE_RECUPERADO,
            disponible_desde=func.now(),
            modificado_en=func.now(),
        )
        .returning(Trabajo.id)
        .execution_options(synchronize_session=False)
    )
    return [fila[0] for fila in filas]
