"""Punto de entrada FastAPI. Los routers de cada módulo se incluyen bajo `PREFIJO_API`.

Cada router protege sus endpoints con `require_sesion` / `require_perfil` (app/modules/seguridad/deps.py).
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import ConfigError, get_settings
from app.core.errors import registrar_manejadores
from app.core.logging import RequestIdMiddleware, configurar_logging
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.salud import router as salud_router
from app.gateway_ia import cerrar_gateway
from app.modules.administracion.router import router as administracion_router
from app.modules.asistente.router import router as asistente_router
from app.modules.auditoria.router import router as auditoria_router
from app.modules.conocimiento.router import router as conocimiento_router
from app.modules.consultas.router import router as consultas_router
from app.modules.documentacion.router import router as documentacion_router
from app.modules.documentacion.router import router_lectura as documentacion_lectura_router
from app.modules.reportes.router import router as reportes_router
from app.modules.seguridad.router import router as sesion_router

PREFIJO_API = "/api/v1"

configurar_logging()
log = logging.getLogger("aima")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Falla rápido con un mensaje claro si la configuración es insegura o incompleta.
    try:
        settings = get_settings()
    except ConfigError as exc:
        log.critical(str(exc))
        raise
    logging.getLogger().setLevel(settings.log_level)
    log.info("backend AIMA iniciado")
    try:
        yield
    finally:
        # Cierre limpio del cliente HTTP del gateway de IA (conexiones keep-alive a Ollama). Una falla
        # acá no debe impedir el apagado ni filtrar detalles: solo se loguea el tipo de excepción.
        try:
            await cerrar_gateway()
        except Exception as exc:  # noqa: BLE001
            log.warning("no se pudo cerrar el gateway de IA (%s)", type(exc).__name__)


def _docs_habilitada() -> bool:
    """Swagger solo con `API_DOCS_HABILITADA=true` (desarrollo o evidencia; T-25). Si la configuración es
    inválida se apaga acá y el arranque falla igual en `lifespan` con el mensaje claro."""
    try:
        return get_settings().api_docs_habilitada
    except ConfigError:
        return False


_DOCS = _docs_habilitada()

app = FastAPI(
    title="AIMA — Asistente Inteligente Mesa de Ayuda",
    version="0.1.0",
    docs_url="/api/docs" if _DOCS else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if _DOCS else None,
    lifespan=lifespan,
)
app.add_middleware(RequestIdMiddleware)
# Último en agregarse = el más externo: las cabeceras de seguridad van en todas las respuestas (T-25).
app.add_middleware(SecurityHeadersMiddleware)
registrar_manejadores(app)
app.include_router(salud_router, prefix=PREFIJO_API)
app.include_router(sesion_router, prefix=PREFIJO_API)
app.include_router(documentacion_router, prefix=PREFIJO_API)
app.include_router(documentacion_lectura_router, prefix=PREFIJO_API)
app.include_router(auditoria_router, prefix=PREFIJO_API)
app.include_router(consultas_router, prefix=PREFIJO_API)
app.include_router(asistente_router, prefix=PREFIJO_API)
app.include_router(administracion_router, prefix=PREFIJO_API)
app.include_router(conocimiento_router, prefix=PREFIJO_API)
app.include_router(reportes_router, prefix=PREFIJO_API)
