"""Schemas del módulo `asistente` (docs/05 "Contrato central: POST /api/v1/consultas/{id}/sugerencias").

- `PedidoSugerencia`: cuerpo opcional `{ "reintento": true }`.
- `SugerenciaRespuesta`: salida 200 (también para EX-01, EX-03, EX-08 y EX-10: la consulta no se pierde).
- `SugerenciaDetalle`: lo que `GET /consultas/{id}` muestra de cada sugerencia (lo arma
  `asistente.service.sugerencias_de_consulta`).
"""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.asistente.models import EstadoSugerencia
from app.modules.consultas.models import EstadoConsulta


class PedidoSugerencia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reintento: bool = False


class AnonimizacionSalida(BaseModel):
    ok: bool
    entidades: list[str]


class FuenteSugerencia(BaseModel):
    ref: str
    tipo: Literal["FRAGMENTO", "CONOCIMIENTO"]
    documento: str | None = None
    seccion: str | None = None
    version: int | None = None
    vigencia: str | None = None
    version_actual: int | None = None
    version_id: uuid.UUID | None = None
    vigente_a_la_fecha: bool | None = None
    consulta_origen_numero: int | None = None


class Tokens(BaseModel):
    entrada: int
    salida: int


class SugerenciaRespuesta(BaseModel):
    sugerencia_id: uuid.UUID | None
    estado_consulta: EstadoConsulta
    texto_sugerido: str | None
    sin_informacion: bool
    confianza: float | None
    requiere_confirmacion: bool
    anonimizacion: AnonimizacionSalida
    avisos: list[str]
    fuentes: list[FuenteSugerencia]
    similares: list[dict[str, object]]
    clasificacion_sugerida: dict[str, str] | None
    modelo: str | None
    tokens: Tokens | None
    tiempo_procesamiento_ms: int


class FuenteCitadaDetalle(BaseModel):
    ref: str | None = None
    tipo: Literal["FRAGMENTO", "CONOCIMIENTO"]
    fragmento_id: uuid.UUID | None
    conocimiento_id: uuid.UUID | None
    relevancia: float | None
    citada_por_modelo: bool
    documento: str | None = None
    version: int | None = None
    version_id: uuid.UUID | None = None
    vigencia_desde: date | None = None
    vigencia_hasta: date | None = None
    seccion: str | None = None
    version_actual: int | None = None
    vigente_a_la_fecha: bool | None = None
    consulta_origen_numero: int | None = None  # solo casos de conocimiento (T-23)


class SugerenciaDetalle(BaseModel):
    id: uuid.UUID
    creado_en: datetime
    texto: str | None
    sin_informacion: bool
    confianza: float | None
    requiere_confirmacion: bool
    anonimizacion_ok: bool
    avisos: list[str]
    estado: EstadoSugerencia
    version_modelo: str | None
    fuentes: list[FuenteCitadaDetalle]
