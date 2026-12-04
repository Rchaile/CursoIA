"""Capa de búsqueda (CLAUDE.md): el resto del sistema usa `RecuperadorInterface`, no pgvector."""

from app.recuperador.interface import (
    AVISO_VERSION_NO_VIGENTE,
    CANDIDATOS_POR_RANKING,
    K_CONOCIMIENTO,
    K_FRAGMENTOS,
    K_RRF,
    UMBRAL_RECUPERACION,
    ConsultaRecuperacion,
    Hallazgo,
    RecuperadorInterface,
)
from app.recuperador.pgvector import PgvectorRecuperador

__all__ = [
    "AVISO_VERSION_NO_VIGENTE",
    "CANDIDATOS_POR_RANKING",
    "K_CONOCIMIENTO",
    "K_FRAGMENTOS",
    "K_RRF",
    "UMBRAL_RECUPERACION",
    "ConsultaRecuperacion",
    "Hallazgo",
    "PgvectorRecuperador",
    "RecuperadorInterface",
]
