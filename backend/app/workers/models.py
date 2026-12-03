"""Tabla `trabajos`: cola de tareas largas en PostgreSQL (`FOR UPDATE SKIP LOCKED`), docs/03-04.

Dueño: `app.workers` (ingesta de documentos, indexación de conocimiento, depuración).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Enum, Index, Integer, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad

TIPOS_TRABAJO: tuple[str, ...] = ("INGESTA_DOCUMENTO", "INDEXAR_CONOCIMIENTO", "DEPURACION")


class EstadoTrabajo(enum.StrEnum):
    PENDIENTE = "PENDIENTE"
    EN_PROCESO = "EN_PROCESO"
    OK = "OK"
    ERROR = "ERROR"


estado_trabajo_enum = Enum(
    EstadoTrabajo, name="estado_trabajo", values_callable=lambda e: [m.value for m in e]
)


class Trabajo(ColumnasTrazabilidad, Base):
    __tablename__ = "trabajos"
    __table_args__ = (
        CheckConstraint("tipo IN ('INGESTA_DOCUMENTO','INDEXAR_CONOCIMIENTO','DEPURACION')", name="tipo"),
        # Parcial, para el `SKIP LOCKED` del worker (docs/04 "Índices", T-13; migración 0002).
        Index(
            "ix_trabajos_disponible_desde_pendientes",
            "disponible_desde",
            postgresql_where=text("estado = 'PENDIENTE'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    tipo: Mapped[str] = mapped_column(Text)
    ref_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    estado: Mapped[EstadoTrabajo] = mapped_column(
        estado_trabajo_enum, server_default=EstadoTrabajo.PENDIENTE.value
    )
    intentos: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    ultimo_error: Mapped[str | None] = mapped_column(Text)
    disponible_desde: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
