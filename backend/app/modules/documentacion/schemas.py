"""Schemas del módulo `documentacion` (HU-07, docs/05: altas, listados y baja de versiones)."""

import uuid
from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.modules.documentacion.models import EstadoVersion

LARGO_MAX_TITULO = 200

Titulo = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LARGO_MAX_TITULO)]


class DocumentoCrear(BaseModel):
    model_config = ConfigDict(extra="forbid")

    seccion_id: int = Field(ge=1, le=32767)
    tipo_documento_id: int = Field(ge=1, le=32767)
    titulo: Titulo


class DocumentoCreado(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seccion_id: int
    tipo_documento_id: int
    titulo: str
    activo: bool | None


class VersionCargada(BaseModel):
    """Versión recién cargada. No expone `ruta_archivo` (ruta interna del servidor)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    documento_id: uuid.UUID
    numero: int
    vigencia_desde: date
    vigencia_hasta: date | None
    formato: str
    hash_sha256: str
    estado: EstadoVersion
    # Si la carga cerró la vigencia abierta de la versión anterior (docs/04, "Reglas de integridad").
    version_cerrada_id: uuid.UUID | None = None


# ---------------------------------------------------------------------------- listados y baja
TAMANO_PAGINA_DEFECTO = 50
TAMANO_PAGINA_MAX = 100


class VersionResumen(BaseModel):
    """Versión para listados (estado de procesamiento). No expone `ruta_archivo` ni el detalle OCR."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    documento_id: uuid.UUID
    numero: int
    vigencia_desde: date
    vigencia_hasta: date | None
    formato: str
    hash_sha256: str
    estado: EstadoVersion
    motivo_revision: str | None  # lo escribe el worker (EX-09), no el usuario
    creado_en: datetime


class DocumentoResumen(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    seccion_id: int
    seccion_nombre: str | None = None
    modulo_id: int | None = None
    tipo_documento_id: int
    titulo: str
    activo: bool | None
    creado_en: datetime
    cantidad_versiones: int
    # Versión de mayor número (la última cargada), con su estado de procesamiento.
    ultima_version: VersionResumen | None


class PaginaDocumentos(BaseModel):
    items: list[DocumentoResumen]
    total: int
    pagina: int
    tamano: int
