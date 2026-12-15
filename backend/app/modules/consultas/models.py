"""Tablas del módulo `consultas`: consultas, respuestas finales, derivaciones y controles
posteriores (docs/04).

- `numero` es el correlativo visual (identity); en URLs se expone solo `id` (UUIDv4).
- `texto_original` es sensible: nunca va a la IA ni a logs. A la IA solo llega `texto_anonimizado`.
- La máquina de estados (`TRANSICIONES`) vive en `consultas/service.py`, no acá.
"""

import enum
import uuid
from datetime import date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad, pk_uuid

DIMENSION_EMBEDDING = 1024


class EstadoConsulta(enum.StrEnum):
    ABIERTA = "ABIERTA"
    PENDIENTE_SUGERENCIA = "PENDIENTE_SUGERENCIA"
    EN_ANALISIS = "EN_ANALISIS"
    REVISION_ANONIMIZACION = "REVISION_ANONIMIZACION"
    DERIVADA = "DERIVADA"
    RESPONDIDA = "RESPONDIDA"
    CERRADA = "CERRADA"


class OrigenRespuesta(enum.StrEnum):
    ACEPTADA = "ACEPTADA"
    CORREGIDA = "CORREGIDA"
    MANUAL = "MANUAL"
    NIVEL_2 = "NIVEL_2"


estado_consulta_enum = Enum(
    EstadoConsulta, name="estado_consulta", values_callable=lambda e: [m.value for m in e]
)
origen_respuesta_enum = Enum(
    OrigenRespuesta, name="origen_respuesta", values_callable=lambda e: [m.value for m in e]
)


class Consulta(ColumnasTrazabilidad, Base):
    __tablename__ = "consultas"
    __table_args__ = (
        UniqueConstraint("numero", name="uq_consultas_numero"),
        CheckConstraint("fecha_problema <= CURRENT_DATE", name="fecha_problema_no_futura"),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    numero: Mapped[int] = mapped_column(BigInteger, Identity(always=False))
    fecha_registro: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    fecha_problema: Mapped[date] = mapped_column(Date)
    canal_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    solicitante: Mapped[str] = mapped_column(Text)
    area_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    modulo_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("modulos.id"))
    asunto: Mapped[str | None] = mapped_column(String(120))  # título corto, solo anonimizado
    texto_original: Mapped[str] = mapped_column(Text)  # sensible: nunca a la IA ni a logs
    texto_anonimizado: Mapped[str | None] = mapped_column(Text)
    entidades_detectadas: Mapped[Any] = mapped_column(JSONB, nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSION_EMBEDDING))
    tipo_sugerido_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    categoria_sugerida_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    tipo_final_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    categoria_final_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    clasificacion_corregida_por: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    estado: Mapped[EstadoConsulta] = mapped_column(
        estado_consulta_enum, server_default=EstadoConsulta.ABIERTA.value
    )
    operador_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    fecha_cierre: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))  # bloqueo optimista


class RespuestaFinal(ColumnasTrazabilidad, Base):
    __tablename__ = "respuestas_finales"
    # Una sola respuesta vigente por consulta; las descartadas ("No se resolvió") quedan en el historial.
    __table_args__ = (
        Index(
            "uq_respuestas_finales_vigente",
            "consulta_id",
            unique=True,
            postgresql_where=text("descartada_en IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    consulta_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("consultas.id"))
    sugerencia_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("sugerencias.id"))
    texto: Mapped[str] = mapped_column(Text)
    origen: Mapped[OrigenRespuesta] = mapped_column(origen_respuesta_enum)
    marca_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    motivo: Mapped[str | None] = mapped_column(Text)
    operador_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    fecha_envio: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    descartada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    descartada_por: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    motivo_descarte: Mapped[str | None] = mapped_column(Text)


class Derivacion(ColumnasTrazabilidad, Base):
    __tablename__ = "derivaciones"

    id: Mapped[uuid.UUID] = pk_uuid()
    consulta_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("consultas.id"))
    area_destino_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    motivo: Mapped[str] = mapped_column(Text)
    fecha_envio: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    fecha_retorno: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    respuesta_nivel_2: Mapped[str | None] = mapped_column(Text)
    observacion: Mapped[str | None] = mapped_column(Text)


class ControlPosterior(ColumnasTrazabilidad, Base):
    __tablename__ = "controles_posteriores"
    __table_args__ = (
        UniqueConstraint("respuesta_id", name="uq_controles_posteriores_respuesta_id"),
        CheckConstraint("resultado IN ('CORRECTA','CORREGIDA')", name="resultado"),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    respuesta_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("respuestas_finales.id"))
    supervisor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    resultado: Mapped[str | None] = mapped_column(Text)
    observacion: Mapped[str | None] = mapped_column(Text)
    fecha: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
