"""Handler `INDEXAR_CONOCIMIENTO` (T-23; docs/06 "Aprendizaje", CP-07).

Lo encola `conocimiento.service.aprobar` en la misma transacción que la aprobación. Pasos (transacciones
cortas: nunca se mantiene una abierta mientras se llama a la IA):

1. *Inicio* (tx): verifica que el trabajo siga siendo de este worker y lee el caso con
   `conocimiento.service.para_indexar` (bloquea la fila). Inexistente → trabajo `ERROR` sin reintento.
   No `APROBADA` (rechazado, dado de baja) → trabajo OK sin indexar: **nunca** se indexa un caso no
   aprobado. Ya indexado → OK (trabajo duplicado). Intentos agotados (reencolado por
   `recuperar_colgados`) → `ERROR`.
2. Anonimización de defensa (principio 3): el texto ya se guardó anonimizado (`proponer`), pero se vuelve
   a pasar por `anonimizar(..., "entrada")`; si no queda completo → `ERROR` sin reintento (no se indexa).
   Se embebe **solo** `pregunta_anonimizada` (la recuperación compara la consulta nueva con la pregunta
   del caso; la respuesta va al prompt, no al embedding).
3. Embedding por `gateway_ia`.
4. *Guardado* (tx): `conocimiento.service.guardar_indice` (solo si sigue `APROBADA`; audita
   `CONOCIMIENTO_INDEXADO`) y trabajo OK.

Fallas de la IA: circuito abierto → el trabajo se devuelve sin consumir intento; timeout u otro
`IAError` → reintento con backoff (60 s, 120 s; `cola.MAX_INTENTOS` = 3); agotado → trabajo `ERROR` y el
caso queda `APROBADA` con `indexado = false` (no se recupera; `ultimo_error` lo explica). Igual que la
ingesta. Logs: solo ids y códigos de resultado, nunca texto.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from app.gateway_ia import IACircuitoAbierto, IAError
from app.modules.conocimiento import service as conocimiento
from app.modules.conocimiento.models import EstadoConocimiento
from app.workers import cola
from app.workers.ingesta import AJENO, Anonimizador, TrabajoTomado

log = logging.getLogger("aima.worker.conocimiento")

TIPO = "INDEXAR_CONOCIMIENTO"
CalculadorEmbeddings = Callable[[list[str]], Awaitable[list[list[float]]]]


@dataclass(frozen=True)
class DependenciasIndexacion:
    sesiones: sessionmaker[Session]
    anonimizar: Anonimizador
    embeddings: CalculadorEmbeddings
    modelo_embedding: str
    espera_circuito_s: float = 60.0


def _log(resultado: str, t: TrabajoTomado) -> None:
    log.info(
        "indexar conocimiento trabajo=%s caso=%s intento=%s",
        t.id,
        t.ref_id,
        t.intentos,
        extra={"evento": "worker.conocimiento", "componente": "worker", "resultado": resultado},
    )


@dataclass(frozen=True)
class _Inicio:
    texto: str | None  # texto a embeber; `None` si no hay que indexar
    resultado: str = ""


def _tx_iniciar(deps: DependenciasIndexacion, t: TrabajoTomado) -> _Inicio:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return _Inicio(None, AJENO)
        caso = conocimiento.para_indexar(s, t.ref_id)
        if caso is None:
            cola.marcar_error(s, t.id, "El caso no existe.", reintentable=False, intentos=t.intentos)
            return _Inicio(None, "caso_inexistente")
        if caso.estado != EstadoConocimiento.APROBADA:
            cola.marcar_ok(s, t.id, intentos=t.intentos)
            return _Inicio(None, "no_aprobado")
        if caso.indexado:
            cola.marcar_ok(s, t.id, intentos=t.intentos)
            return _Inicio(None, "ya_indexado")
        if t.intentos > cola.MAX_INTENTOS:
            cola.marcar_error(s, t.id, "Intentos agotados.", reintentable=False, intentos=t.intentos)
            return _Inicio(None, "agotado")
        return _Inicio(caso.pregunta_anonimizada)


def _tx_cerrar(deps: DependenciasIndexacion, t: TrabajoTomado, error: str, *, reintentable: bool) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        reintenta = cola.marcar_error(s, t.id, error, reintentable=reintentable, intentos=t.intentos)
        return "reintento" if reintenta else "error"


def _tx_devolver(deps: DependenciasIndexacion, t: TrabajoTomado) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        cola.devolver(
            s,
            t.id,
            deps.espera_circuito_s,
            "Servicio de IA suspendido (circuito abierto).",
            intentos=t.intentos,
        )
        return "circuito_abierto"


def _tx_guardar(deps: DependenciasIndexacion, t: TrabajoTomado, vector: list[float]) -> str:
    with deps.sesiones.begin() as s:
        if not cola.es_duenio(s, t.id, t.intentos):
            return AJENO
        guardado = conocimiento.guardar_indice(s, t.ref_id, vector, deps.modelo_embedding)
        cola.marcar_ok(s, t.id, intentos=t.intentos)
        return "indexado" if guardado else "no_aprobado"


async def procesar(t: TrabajoTomado, deps: DependenciasIndexacion) -> str:
    """Procesa un trabajo `INDEXAR_CONOCIMIENTO` ya tomado (`EN_PROCESO`). Devuelve un código de resultado."""
    inicio = _tx_iniciar(deps, t)
    if inicio.texto is None:
        _log(inicio.resultado, t)
        return inicio.resultado
    anon = deps.anonimizar(inicio.texto, "entrada")
    if not anon.completo or not anon.texto.strip():
        resultado = _tx_cerrar(deps, t, "Anonimización incompleta: el caso no se indexa.", reintentable=False)
        _log(resultado, t)
        return resultado
    try:
        vectores = await deps.embeddings([anon.texto])
        if len(vectores) != 1:
            raise IAError("El servicio de IA devolvió una cantidad de vectores inesperada.")
    except IACircuitoAbierto:
        resultado = _tx_devolver(deps, t)
        _log(resultado, t)
        return resultado
    except IAError as exc:
        resultado = _tx_cerrar(deps, t, f"IA: {type(exc).__name__}", reintentable=True)
        _log(resultado, t)
        return resultado
    try:
        resultado = _tx_guardar(deps, t, vectores[0])
    except Exception as exc:  # noqa: BLE001 — p. ej. vector de dimensión incorrecta: reintentar
        log.error(
            "indexar conocimiento error inesperado trabajo=%s tipo=%s",
            t.id,
            type(exc).__name__,
            extra={"evento": "worker.conocimiento", "componente": "worker", "resultado": "error"},
        )
        resultado = _tx_cerrar(deps, t, f"Error inesperado: {type(exc).__name__}", reintentable=True)
    _log(resultado, t)
    return resultado
