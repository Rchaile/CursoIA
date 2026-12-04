"""Tablas del módulo `asistente`: sugerencias del modelo y fuentes citadas (docs/04).

Una fuente citada apunta a un fragmento **o** a un conocimiento, nunca a ambos (CHECK).
"""

import enum
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, Enum, ForeignKey, Integer, Numeric, String, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad, pk_uuid

# Avisos posibles en `sugerencias.avisos` (docs/04).
AVISOS: tuple[str, ...] = ("VERSION_NO_VIGENTE_A_LA_FECHA", "CONFLICTO_FUENTES", "BAJA_CONFIANZA")


class EstadoSugerencia(enum.StrEnum):
    GENERADA = "GENERADA"
    ACEPTADA = "ACEPTADA"
    CORREGIDA = "CORREGIDA"
    DESCARTADA = "DESCARTADA"


estado_sugerencia_enum = Enum(
    EstadoSugerencia, name="estado_sugerencia", values_callable=lambda e: [m.value for m in e]
)


class Sugerencia(ColumnasTrazabilidad, Base):
    __tablename__ = "sugerencias"

    id: Mapped[uuid.UUID] = pk_uuid()
    consulta_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("consultas.id"))
    texto: Mapped[str | None] = mapped_column(Text)
    confianza: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    sin_informacion: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    version_modelo: Mapped[str | None] = mapped_column(Text)
    modelo_embedding: Mapped[str | None] = mapped_column(Text)
    anonimizacion_ok: Mapped[bool] = mapped_column(Boolean)
    avisos: Mapped[Any] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    tokens_entrada: Mapped[int | None] = mapped_column(Integer)
    tokens_salida: Mapped[int | None] = mapped_column(Integer)
    tiempo_ms: Mapped[int | None] = mapped_column(Integer)
    estado: Mapped[EstadoSugerencia] = mapped_column(
        estado_sugerencia_enum, server_default=EstadoSugerencia.GENERADA.value
    )
    motivo_descarte: Mapped[str | None] = mapped_column(Text)


class FuenteCitada(ColumnasTrazabilidad, Base):
    __tablename__ = "fuentes_citadas"
    __table_args__ = (
        CheckConstraint(
            "(fragmento_id IS NULL) <> (conocimiento_id IS NULL)",
            name="fragmento_xor_conocimiento",
        ),
        CheckConstraint("ref IS NULL OR ref ~ '^[FC][0-9]+$'", name="ref_formato"),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    sugerencia_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("sugerencias.id"))
    fragmento_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("fragmentos.id"))
    conocimiento_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("conocimiento.id"))
    ref: Mapped[str | None] = mapped_column(String(8))  # F1.. / C1.. del prompt; NULL en filas previas a 0005
    relevancia: Mapped[Decimal | None] = mapped_column(Numeric(4, 3))
    citada_por_modelo: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
