"""Tabla del módulo `auditoria` (docs/04, docs/07).

Solo inserción: la migración revoca UPDATE/DELETE/TRUNCATE al rol de la app (`aima_app`) y además
instala triggers que rechazan UPDATE, DELETE y TRUNCATE (los GRANT no alcanzan a un superusuario,
y hoy `aima_app` lo es; ADR-008). No lleva las columnas de trazabilidad: `usuario_id` y
`fecha_hora` cumplen ese rol y una fila nunca se modifica.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, Text, Uuid, func
from sqlalchemy.dialects.postgresql import INET, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Auditoria(Base):
    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    usuario_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    fecha_hora: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ip: Mapped[str | None] = mapped_column(INET)
    accion: Mapped[str] = mapped_column(Text)
    entidad: Mapped[str | None] = mapped_column(Text)
    entidad_id: Mapped[str | None] = mapped_column(Text)
    valor_anterior: Mapped[Any] = mapped_column(JSONB, nullable=True)
    valor_nuevo: Mapped[Any] = mapped_column(JSONB, nullable=True)
