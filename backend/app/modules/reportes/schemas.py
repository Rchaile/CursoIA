"""Schemas del tablero (docs/05 "Indicadores"). Solo cuentas, y asuntos ya anonimizados."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.modules.consultas.models import EstadoConsulta, OrigenRespuesta


class Cantidad(BaseModel):
    cantidad: int
    porcentaje: float | None  # None si no hay sobre qué calcular


class Indicadores(BaseModel):
    total: int
    por_estado: dict[EstadoConsulta, int]
    respondidas: int
    por_origen: dict[OrigenRespuesta, int]
    minutos_medios_respuesta: float | None
    aceptadas: Cantidad  # sobre las respondidas
    derivadas: Cantidad  # sobre el total
    reabiertas: Cantidad  # "No se resolvió", sobre el total


class Faltante(BaseModel):
    consulta_id: uuid.UUID
    numero: int
    asunto: str | None
    estado: EstadoConsulta
    motivo: Literal["SIN_DOCUMENTACION", "BAJA_CONFIANZA"]
    fecha: datetime


class Faltantes(BaseModel):
    total: int
    items: list[Faltante]
