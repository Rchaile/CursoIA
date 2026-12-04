"""Schemas del módulo `consultas` (HU-02, RF-03; docs/05, docs/08 pantallas 1, 2 y 3).

- `ConsultaCrear`: cuerpo de `POST /consultas`. `hide_input_in_errors`: un 422 nunca devuelve ni loguea
  el texto recibido (puede traer datos del afiliado).
- `ConsultaResumen`: ítem de la bandeja. **No** incluye `texto_original` ni `texto_anonimizado`.
- `ConsultaDetalle`: `GET /consultas/{id}`. Lo ven OPERADOR y SUPERVISOR (mesa compartida, decisión
  2026-12-04); ningún otro perfil recibe `texto_original`.
"""

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.modules.asistente.schemas import SugerenciaDetalle
from app.modules.consultas.models import EstadoConsulta, OrigenRespuesta

TAMANO_PAGINA_DEFECTO = 50
TAMANO_PAGINA_MAX = 100
# Tope de `pagina`: (pagina - 1) * TAMANO_PAGINA_MAX tiene que entrar en el BIGINT del OFFSET.
PAGINA_MAX = (2**63 - 1) // TAMANO_PAGINA_MAX

LARGO_MAX_SOLICITANTE = 200
# Propuesta (docs no fija un tope): suficiente para una consulta de mesa de ayuda y muy por debajo del
# máximo del anonimizador (100.000, `TEXTO_EXCEDIDO`).
LARGO_MAX_TEXTO = 10_000
ID_CATALOGO_MAX = 32767  # smallint


def _sin_nul(valor: str) -> str:
    # PostgreSQL no admite el byte NUL en `text`: sin esta validación sería un 500.
    if "\x00" in valor:
        raise ValueError("El texto contiene caracteres no permitidos.")
    return valor


# `solicitante` es dato personal (puede ser el nombre del afiliado): se guarda y se muestra al operador y
# al supervisor, pero nunca va a prompts, embeddings ni logs (T-18: a la IA solo `texto_anonimizado`).
Solicitante = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_SOLICITANTE),
    AfterValidator(_sin_nul),
]
TextoConsulta = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_TEXTO),
    AfterValidator(_sin_nul),
]
IdCatalogo = Annotated[int, Field(ge=1, le=ID_CATALOGO_MAX)]


class ConsultaCrear(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    fecha_problema: date
    canal_id: IdCatalogo
    area_id: IdCatalogo
    modulo_id: IdCatalogo
    solicitante: Solicitante
    texto: TextoConsulta


class ConsultaResumen(BaseModel):
    """Fila de la bandeja (docs/08, pantalla 1)."""

    id: uuid.UUID
    numero: int
    fecha_registro: datetime
    fecha_problema: date
    canal_id: int
    canal_codigo: str | None
    solicitante: str
    estado: EstadoConsulta
    marca_codigo: str | None
    operador_id: uuid.UUID


class PaginaConsultas(BaseModel):
    items: list[ConsultaResumen]
    total: int
    pagina: int
    tamano: int


class DerivacionDetalle(BaseModel):
    id: uuid.UUID
    area_destino_id: int
    motivo: str
    fecha_envio: datetime
    fecha_retorno: datetime | None
    respuesta_nivel_2: str | None
    observacion: str | None


class RespuestaDetalle(BaseModel):
    id: uuid.UUID
    sugerencia_id: uuid.UUID | None
    texto: str
    origen: OrigenRespuesta
    marca_codigo: str | None
    motivo: str | None
    operador_id: uuid.UUID
    fecha_envio: datetime


class AnonimizacionEntrada(BaseModel):
    """Resultado de la anonimización de entrada: tipos y cantidades, nunca valores (docs/07)."""

    completa: bool
    entidades: list[str]
    cantidades: dict[str, int]
    motivos: list[str]


class ConsultaDetalle(BaseModel):
    id: uuid.UUID
    numero: int
    fecha_registro: datetime
    fecha_problema: date
    canal_id: int
    canal_codigo: str | None
    area_id: int
    area_codigo: str | None
    modulo_id: int
    modulo_codigo: str | None
    solicitante: str
    texto_original: str
    texto_anonimizado: str | None
    anonimizacion: AnonimizacionEntrada
    estado: EstadoConsulta
    operador_id: uuid.UUID
    fecha_cierre: datetime | None
    version: int
    derivaciones: list[DerivacionDetalle]
    respuesta: RespuestaDetalle | None
    sugerencias: list[SugerenciaDetalle] = []  # T-18: las arma `asistente.service`, más reciente primero
