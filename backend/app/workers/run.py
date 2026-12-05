"""Proceso worker: consume la cola `trabajos` (`python -m app.workers.run`, servicio `worker` del compose).

Bucle: recupera trabajos colgados → toma el siguiente (`FOR UPDATE SKIP LOCKED`, commit inmediato
para publicar `EN_PROCESO`) → lo despacha a su handler → si no hubo trabajo, espera `ESPERA_S`.

Handlers registrados: `INGESTA_DOCUMENTO` e `INDEXAR_CONOCIMIENTO` (T-23, `workers/conocimiento.py`).
`DEPURACION` (post-MVP) todavía no tiene handler: el worker no lo toma y queda `PENDIENTE`.

Anonimización (principio 3): la ingesta y la indexación de conocimiento necesitan `app.modules.anonimizacion.service.anonimizar`
(Día 2). Mientras no exista, el worker **no toma** trabajos de ingesta (quedan `PENDIENTE` y se
procesan cuando el anonimizador esté desplegado): nada sin anonimizar llega a los embeddings.

Circuito de IA abierto → no se toman trabajos que necesitan IA hasta que se cierre.
"""

import asyncio
import contextlib
import importlib
import logging
import os
import signal
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy.orm import Session, sessionmaker

from app.workers import cola, ingesta
from app.workers import conocimiento as indexacion

log = logging.getLogger("aima.worker")

ESPERA_S = 2.0
VARIABLE_LOTE = "IA_LOTE_EMBEDDINGS"  # provisorio: pasar a Settings (app/core/config.py, backend-api)
LOTE_MAXIMO = 64
ESPERA_ERROR_S = 10.0
CICLOS_ENTRE_RECUPERACIONES = 30

Handler = Callable[[ingesta.TrabajoTomado], Awaitable[str]]


def anonimizador_disponible() -> ingesta.Anonimizador | None:
    """`anonimizacion.service.anonimizar` si ya está implementado (T de anonimización), si no `None`."""
    try:
        modulo = importlib.import_module("app.modules.anonimizacion.service")
    except ImportError:
        return None
    return getattr(modulo, "anonimizar", None)


@dataclass
class Worker:
    sesiones: sessionmaker[Session]
    handlers: dict[str, Handler]
    circuito_abierto: Callable[[], bool] = lambda: False
    tipos_con_ia: frozenset[str] = frozenset({ingesta.TIPO, indexacion.TIPO})
    _ciclos: int = field(default=0, init=False)

    def tipos_habilitados(self) -> tuple[str, ...]:
        tipos = tuple(sorted(self.handlers))
        if self.circuito_abierto():
            tipos = tuple(t for t in tipos if t not in self.tipos_con_ia)
        return tipos

    def recuperar(self) -> None:
        with self.sesiones.begin() as s:
            ids = cola.recuperar_colgados(s)
        if ids:
            log.warning(
                "trabajos colgados reencolados: %s",
                len(ids),
                extra={"evento": "worker.recuperacion", "componente": "worker", "resultado": "reencolados"},
            )

    def tomar(self) -> ingesta.TrabajoTomado | None:
        with self.sesiones.begin() as s:
            t = cola.tomar_siguiente(s, self.tipos_habilitados())
            if t is None:
                return None
            return ingesta.TrabajoTomado(id=t.id, tipo=t.tipo, ref_id=t.ref_id, intentos=t.intentos)

    async def ciclo(self) -> bool:
        """Procesa como máximo un trabajo. Devuelve `True` si procesó alguno."""
        if self._ciclos % CICLOS_ENTRE_RECUPERACIONES == 0:
            self.recuperar()
        self._ciclos += 1
        trabajo = self.tomar()
        if trabajo is None:
            return False
        await self.handlers[trabajo.tipo](trabajo)
        return True


def lote_embeddings() -> int:
    """Tamaño de lote de embeddings (`IA_LOTE_EMBEDDINGS`, 1..64; 8 por defecto o si el valor es inválido)."""
    try:
        valor = int(os.environ.get(VARIABLE_LOTE, ingesta.LOTE_EMBEDDINGS))
    except ValueError:
        return ingesta.LOTE_EMBEDDINGS
    return valor if 1 <= valor <= LOTE_MAXIMO else ingesta.LOTE_EMBEDDINGS


def armar_worker() -> Worker:
    from app.core.config import get_settings
    from app.core.db import get_sessionmaker
    from app.gateway_ia import embeddings, estado_circuito

    settings = get_settings()
    sesiones = get_sessionmaker()
    handlers: dict[str, Handler] = {}
    anonimizar = anonimizador_disponible()
    if anonimizar is None:
        log.warning(
            "anonimizador no disponible: no se toman trabajos de ingesta",
            extra={"evento": "worker.inicio", "componente": "worker", "resultado": "sin_anonimizador"},
        )
    else:
        deps = ingesta.DependenciasIngesta(
            sesiones=sesiones,
            archivos_dir=settings.archivos_dir,
            anonimizar=anonimizar,
            embeddings=embeddings,
            modelo_embedding=settings.ia_modelo_emb,
            espera_circuito_s=float(settings.ia_cb_open_s),
            lote_embeddings=lote_embeddings(),
        )

        async def _ingesta(t: ingesta.TrabajoTomado) -> str:
            return await ingesta.procesar(t, deps)

        handlers[ingesta.TIPO] = _ingesta

        deps_indexacion = indexacion.DependenciasIndexacion(
            sesiones=sesiones,
            anonimizar=anonimizar,
            embeddings=embeddings,
            modelo_embedding=settings.ia_modelo_emb,
            espera_circuito_s=float(settings.ia_cb_open_s),
        )

        async def _indexar(t: ingesta.TrabajoTomado) -> str:
            return await indexacion.procesar(t, deps_indexacion)

        handlers[indexacion.TIPO] = _indexar
    return Worker(
        sesiones=sesiones, handlers=handlers, circuito_abierto=lambda: estado_circuito() == "abierto"
    )


async def main() -> None:
    from app.core.config import get_settings
    from app.core.logging import configurar_logging
    from app.gateway_ia import cerrar_gateway

    configurar_logging(get_settings().log_level)
    detener = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError, RuntimeError):  # Windows: sin add_signal_handler
            loop.add_signal_handler(sig, detener.set)

    worker = armar_worker()
    log.info("worker iniciado", extra={"evento": "worker.inicio", "componente": "worker", "resultado": "ok"})
    try:
        while not detener.is_set():
            try:
                procesado = await worker.ciclo()
                espera = 0.0 if procesado else ESPERA_S
            except Exception as exc:  # noqa: BLE001 — base caída u otra falla: esperar y seguir
                log.error(
                    "falla del ciclo del worker: %s",
                    type(exc).__name__,
                    extra={"evento": "worker.ciclo", "componente": "worker", "resultado": "error"},
                )
                espera = ESPERA_ERROR_S
            if espera:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(detener.wait(), timeout=espera)
    finally:
        await cerrar_gateway()
        log.info("worker detenido", extra={"evento": "worker.fin", "componente": "worker", "resultado": "ok"})


if __name__ == "__main__":
    asyncio.run(main())
