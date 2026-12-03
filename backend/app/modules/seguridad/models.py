"""Tablas del módulo `seguridad`: perfiles y usuarios (docs/04)."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, SmallInteger, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad, pk_uuid


class Perfil(ColumnasTrazabilidad, Base):
    __tablename__ = "perfiles"
    __table_args__ = (UniqueConstraint("codigo", name="uq_perfiles_codigo"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text)
    nombre: Mapped[str] = mapped_column(Text)
    permisos: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))


class Usuario(ColumnasTrazabilidad, Base):
    __tablename__ = "usuarios"
    __table_args__ = (UniqueConstraint("id_login", name="uq_usuarios_id_login"),)

    id: Mapped[uuid.UUID] = pk_uuid()
    id_login: Mapped[str] = mapped_column(Text)
    nombre: Mapped[str] = mapped_column(Text)
    perfil_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("perfiles.id"))
    activo: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    ultimo_ingreso: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
