"""Tablas del módulo `seguridad`: perfiles, usuarios (docs/04) y sesiones (T-08).

`sesiones` hace persistente la revocación de la cookie `aima_session` (logout, baja en el login
institucional, usuario desactivado o perfil inválido en AIMA). La inactividad se sigue controlando
con la marca firmada de la cookie; la tabla solo dice si el `sid` existe y no fue revocado.
Depuración de sesiones viejas: pendiente (tarea posterior, p. ej. junto con la depuración del worker).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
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


MOTIVOS_REVOCACION = ("LOGOUT", "INACTIVO_INSTITUCIONAL", "USUARIO_DESACTIVADO", "PERFIL_INVALIDO")


class Sesion(Base):
    """Sesión emitida en un login. Sin columnas de trazabilidad: `creada_en`/`revocada_en` ya lo son."""

    __tablename__ = "sesiones"
    __table_args__ = (
        CheckConstraint(
            "motivo_revocacion IS NULL OR motivo_revocacion IN "
            "('LOGOUT', 'INACTIVO_INSTITUCIONAL', 'USUARIO_DESACTIVADO', 'PERFIL_INVALIDO')",
            name="motivo_revocacion",
        ),
        CheckConstraint("(revocada_en IS NULL) = (motivo_revocacion IS NULL)", name="revocacion_completa"),
        # Revocar todas las sesiones de un usuario (baja) y, a futuro, depurar por usuario.
        Index("ix_sesiones_usuario_id", "usuario_id"),
    )

    sid: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    usuario_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    creada_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revocada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_revocacion: Mapped[str | None] = mapped_column(Text)
