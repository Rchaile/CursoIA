"""Tablas del módulo `administracion`: catálogos genéricos y parámetros (docs/04)."""

from typing import Any

from sqlalchemy import Boolean, ForeignKey, SmallInteger, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad

# Tipos de catálogo previstos en docs/04 (el seed es T-07).
TIPOS_CATALOGO: tuple[str, ...] = (
    "TIPO_CONSULTA",
    "CATEGORIA",
    "CANAL",
    "AREA",
    "TIPO_DOCUMENTO",
    "MARCA_RESOLUCION",
    "AREA_NIVEL2",
)


class Catalogo(ColumnasTrazabilidad, Base):
    __tablename__ = "catalogos"
    __table_args__ = (UniqueConstraint("tipo", "codigo", name="uq_catalogos_tipo_codigo"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    tipo: Mapped[str] = mapped_column(Text)
    codigo: Mapped[str] = mapped_column(Text)
    nombre: Mapped[str] = mapped_column(Text)
    padre_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    activo: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class Parametro(ColumnasTrazabilidad, Base):
    """Umbrales y parámetros (umbral_confianza, umbral_recuperacion, k_fragmentos, ...)."""

    __tablename__ = "parametros"

    clave: Mapped[str] = mapped_column(Text, primary_key=True)
    valor: Mapped[Any] = mapped_column(JSONB)
    descripcion: Mapped[str | None] = mapped_column(Text)
