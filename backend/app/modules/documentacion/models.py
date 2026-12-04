"""Tablas del módulo `documentacion`: módulos funcionales, secciones, documentos, versiones y
fragmentos (docs/04, docs/06).

- Vigencias: CHECK `vigencia_hasta >= vigencia_desde` y EXCLUDE USING gist que impide el
  solapamiento de vigencias de un mismo documento (CP-08; requiere `btree_gist`).
- `fragmentos.texto` ya está anonimizado; `texto_tsv` es una columna generada (config 'spanish')
  con índice GIN y `embedding` (1024, bge-m3) tiene índice HNSW por distancia coseno.
"""

import enum
import uuid
from datetime import date

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    Uuid,
    column,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.modules import ColumnasTrazabilidad, pk_uuid

DIMENSION_EMBEDDING = 1024
FORMATOS_PERMITIDOS: tuple[str, ...] = ("pdf", "jpg", "png", "csv", "txt")


class EstadoVersion(enum.StrEnum):
    CARGADA = "CARGADA"
    PROCESANDO = "PROCESANDO"
    INDEXADA = "INDEXADA"
    PARA_REVISION = "PARA_REVISION"
    VIGENCIA_CERRADA = "VIGENCIA_CERRADA"
    ARCHIVADA = "ARCHIVADA"


estado_version_enum = Enum(
    EstadoVersion, name="estado_version", values_callable=lambda e: [m.value for m in e]
)


class Modulo(ColumnasTrazabilidad, Base):
    __tablename__ = "modulos"
    __table_args__ = (UniqueConstraint("codigo", name="uq_modulos_codigo"),)

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    codigo: Mapped[str] = mapped_column(Text)
    nombre: Mapped[str] = mapped_column(Text)
    en_piloto: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    activo: Mapped[bool | None] = mapped_column(Boolean, server_default=text("true"))


class Seccion(ColumnasTrazabilidad, Base):
    __tablename__ = "secciones"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    modulo_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("modulos.id"))
    nombre: Mapped[str] = mapped_column(Text)
    activo: Mapped[bool | None] = mapped_column(Boolean, server_default=text("true"))


class Documento(ColumnasTrazabilidad, Base):
    __tablename__ = "documentos"

    id: Mapped[uuid.UUID] = pk_uuid()
    seccion_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("secciones.id"))
    tipo_documento_id: Mapped[int] = mapped_column(SmallInteger, ForeignKey("catalogos.id"))
    titulo: Mapped[str] = mapped_column(Text)
    responsable_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("usuarios.id"))
    activo: Mapped[bool | None] = mapped_column(Boolean, server_default=text("true"))


class DocumentoVersion(ColumnasTrazabilidad, Base):
    __tablename__ = "documento_versiones"
    __table_args__ = (
        UniqueConstraint("documento_id", "numero", name="uq_documento_versiones_documento_numero"),
        # docs/06 paso 1: SHA-256 duplicado → rechazo (CP-08). Ver desvío en el reporte de T-06.
        UniqueConstraint("hash_sha256", name="uq_documento_versiones_hash_sha256"),
        CheckConstraint("formato IN ('pdf','jpg','png','csv','txt')", name="formato"),
        CheckConstraint(
            "vigencia_hasta IS NULL OR vigencia_hasta >= vigencia_desde",
            name="vigencia",
        ),
        # Sin solapamiento de vigencias del mismo documento ('[]': ambos extremos inclusive;
        # vigencia_hasta NULL = sin fin).
        ExcludeConstraint(
            (column("documento_id"), "="),
            (func.daterange(column("vigencia_desde"), column("vigencia_hasta"), text("'[]'")), "&&"),
            name="ex_documento_versiones_vigencia_solapada",
            using="gist",
        ),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    documento_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("documentos.id"))
    numero: Mapped[int] = mapped_column(Integer)
    vigencia_desde: Mapped[date] = mapped_column(Date)
    vigencia_hasta: Mapped[date | None] = mapped_column(Date)
    formato: Mapped[str] = mapped_column(Text)
    ruta_archivo: Mapped[str] = mapped_column(Text)
    hash_sha256: Mapped[str] = mapped_column(CHAR(64))
    estado: Mapped[EstadoVersion] = mapped_column(
        estado_version_enum, server_default=EstadoVersion.CARGADA.value
    )
    motivo_revision: Mapped[str | None] = mapped_column(Text)
    metadatos_ocr: Mapped[dict | None] = mapped_column(JSONB)


class Fragmento(ColumnasTrazabilidad, Base):
    __tablename__ = "fragmentos"
    __table_args__ = (
        Index(
            "ix_fragmentos_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
        Index("ix_fragmentos_texto_tsv_gin", "texto_tsv", postgresql_using="gin"),
        # T-17: filtro del recuperador por versiones vigentes y baja/ingesta por versión.
        Index("ix_fragmentos_version_id", "version_id"),
    )

    id: Mapped[uuid.UUID] = pk_uuid()
    version_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("documento_versiones.id"))
    orden: Mapped[int] = mapped_column(Integer)
    pagina: Mapped[int | None] = mapped_column(Integer)
    titulo_seccion: Mapped[str | None] = mapped_column(Text)
    texto: Mapped[str] = mapped_column(Text)  # ya anonimizado
    texto_tsv: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed("to_tsvector('spanish'::regconfig, texto)", persisted=True)
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(DIMENSION_EMBEDDING))
    modelo_embedding: Mapped[str | None] = mapped_column(Text)
    activo: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
