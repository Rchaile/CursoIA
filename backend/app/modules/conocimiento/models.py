"""Tabla del módulo `conocimiento`: respuestas validadas reutilizables (docs/04).

Segregación de funciones: CHECK `aprobador_id <> autor_id` en BD (además de la validación en el
servicio, CP-10). `embedding` (1024) con índice HNSW por distancia coseno.
"""

import enum
import uuid
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad, pk_uuid

DIMENSION_EMBEDDING = 1024


class EstadoConocimiento(enum.StrEnum):
    PROPUESTA = "PROPUESTA"
    PENDIENTE_APROBACION = "PENDIENTE_APROBACION"
    APROBADA = "APROBADA"
    RECHAZADA = "RECHAZADA"
    DADA_DE_BAJA = "DADA_DE_BAJA"


estado_conocimiento_enum = Enum(
    EstadoConocimiento, name="estado_conocimiento", values_callable=lambda e: [m.value for m in e]
)


class Conocimiento(ColumnasTrazabilidad, Base):
    __tablename__ = "conocimiento"
    __table_args__ = (
        UniqueConstraint("respuesta_id", name="uq_conocimiento_respuesta_id"),
        CheckConstraint(
            "aprobador_id IS NULL OR aprobador_id <> autor_id",
            name="autor_distinto_aprobador",
        ),
        Index(
            "ix_conocimiento_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    respuesta_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("respuestas_finales.id"))
    modulo_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("modulos.id"))
    pregunta_anonimizada: Mapped[str] = mapped_column(Text)
    respuesta: Mapped[str] = mapped_column(Text)
    autor_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    estado: Mapped[EstadoConocimiento] = mapped_column(
        estado_conocimiento_enum, server_default=EstadoConocimiento.PENDIENTE_APROBACION.value
    )
    aprobador_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    fecha_aprobacion: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    motivo_rechazo: Mapped[str | None] = mapped_column(Text)
    # Heredadas del documento fuente, si lo hay.
    vigencia_desde: Mapped[date | None] = mapped_column(Date)
    vigencia_hasta: Mapped[date | None] = mapped_column(Date)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSION_EMBEDDING))
    modelo_embedding: Mapped[str | None] = mapped_column(Text)
    indexado: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
