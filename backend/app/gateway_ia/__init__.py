"""Gateway de IA: único punto de acceso a Ollama (ver docs/06-rag-ia.md y docs/05-api.md)."""

from app.gateway_ia.circuito import CircuitBreaker, EstadoCircuito
from app.gateway_ia.client import (
    DIMENSION_EMBEDDINGS,
    CatalogoClasificacion,
    Clasificacion,
    GatewayIA,
    Generacion,
    Mensaje,
    cerrar_gateway,
    clasificar,
    embeddings,
    establecer_gateway,
    estado_circuito,
    generar,
    obtener_gateway,
    parsear_clasificacion,
    ping,
)
from app.gateway_ia.errores import IACircuitoAbierto, IAError, IARespuestaInvalida, IATimeout

__all__ = [
    "DIMENSION_EMBEDDINGS",
    "CatalogoClasificacion",
    "CircuitBreaker",
    "Clasificacion",
    "EstadoCircuito",
    "GatewayIA",
    "Generacion",
    "IACircuitoAbierto",
    "IAError",
    "IARespuestaInvalida",
    "IATimeout",
    "Mensaje",
    "cerrar_gateway",
    "clasificar",
    "embeddings",
    "establecer_gateway",
    "estado_circuito",
    "generar",
    "obtener_gateway",
    "parsear_clasificacion",
    "ping",
]
