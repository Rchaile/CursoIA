"""Schemas del módulo `conocimiento` (T-23; HU-06, RF-13/14, CU-04; docs/05, docs/08 pantalla 6).

- `CasoConocimiento`: ítem de la bandeja de aprobación y detalle. Solo texto **anonimizado**
  (`pregunta_anonimizada`, `respuesta`): lo ven SUPERVISOR y REFERENTE, que no acceden al original.
- `RechazoCaso`: cuerpo de `POST /conocimiento/{id}/rechazar` (`motivo` obligatorio, con al menos un
  carácter visible; el servicio lo anonimiza antes de guardarlo).
  `hide_input_in_errors`: un 422 nunca devuelve el texto recibido.
"""

import unicodedata
import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.modules.conocimiento.models import EstadoConocimiento

TAMANO_PAGINA_DEFECTO = 20  # docs/08: paginación de 20 en las bandejas
TAMANO_PAGINA_MAX = 100
PAGINA_MAX = (2**63 - 1) // TAMANO_PAGINA_MAX  # (pagina - 1) * tamano entra en el BIGINT del OFFSET
LARGO_MAX_MOTIVO = 2_000


def _sin_nul(valor: str) -> str:
    if "\x00" in valor:  # PostgreSQL no admite NUL en `text`
        raise ValueError("El texto contiene caracteres no permitidos.")
    return valor


def _visible(valor: str) -> str:
    # Un motivo de solo espacios o caracteres invisibles/de formato (categoría Cf: U+200B, U+200C, U+200D,
    # U+2060, U+FEFF...) no es un motivo: 422.
    if not any(not ch.isspace() and unicodedata.category(ch) != "Cf" for ch in valor):
        raise ValueError("El motivo no puede estar vacío.")
    return valor


Motivo = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_MOTIVO),
    AfterValidator(_sin_nul),
    AfterValidator(_visible),
]


class UsuarioResumen(BaseModel):
    id: uuid.UUID
    nombre: str | None


class CasoConocimiento(BaseModel):
    id: uuid.UUID
    estado: EstadoConocimiento
    modulo_id: int
    pregunta_anonimizada: str
    respuesta: str
    consulta_numero: int | None  # número visual de la consulta de origen
    origen: str | None  # origen de la respuesta final: CORREGIDA, MANUAL, NIVEL_2
    marca_codigo: str | None
    autor: UsuarioResumen
    es_propia: bool  # quien pide es el autor (o redactó la respuesta): no puede aprobar ni rechazar
    revisor: UsuarioResumen | None  # quien aprobó o rechazó
    fecha_revision: datetime | None
    motivo_rechazo: str | None
    indexado: bool  # APROBADA y con embedding: ya se usa como [C#]
    creado_en: datetime


class PaginaConocimiento(BaseModel):
    items: list[CasoConocimiento]
    total: int
    pagina: int
    tamano: int


class RechazoCaso(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    motivo: Motivo
