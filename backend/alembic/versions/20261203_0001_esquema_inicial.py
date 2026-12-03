"""Esquema inicial de AIMA (docs/04-modelo-datos.md).

Crea extensiones (vector, pgcrypto, btree_gist), enums, todas las tablas del MVP con sus
constraints (CHECK, UNIQUE, EXCLUDE USING gist de vigencias), índices HNSW (coseno) y GIN
(tsvector 'spanish'), y protege `auditoria` como tabla de solo inserción.

Revisado a mano sobre el autogenerado: enums explícitos (create/drop), extensiones, triggers y
GRANT de auditoría (Alembic no los autogenera). Todas las PK, FK, UNIQUE, CHECK, EXCLUDE e índices
llevan nombre explícito según la `naming_convention` de `app.core.db.Base`
(pk_<tabla>, fk_<tabla>_<columna>_<tabla_referida>, uq_, ck_, ex_, ix_). Van envueltos en
`op.f()` porque Alembic aplica la `naming_convention` de `target_metadata` a `op.create_table`:
sin `op.f()` la plantilla `ck_%(table_name)s_%(constraint_name)s` duplicaría el prefijo.

Revision ID: 0001
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIMENSION_EMBEDDING = 1024
EXTENSIONES = ("vector", "pgcrypto", "btree_gist")

ESTADO_TRABAJO = postgresql.ENUM(
    "PENDIENTE", "EN_PROCESO", "OK", "ERROR", name="estado_trabajo", create_type=False
)
ESTADO_CONSULTA = postgresql.ENUM(
    "ABIERTA",
    "PENDIENTE_SUGERENCIA",
    "EN_ANALISIS",
    "REVISION_ANONIMIZACION",
    "DERIVADA",
    "RESPONDIDA",
    "CERRADA",
    name="estado_consulta",
    create_type=False,
)
ESTADO_VERSION = postgresql.ENUM(
    "CARGADA",
    "PROCESANDO",
    "INDEXADA",
    "PARA_REVISION",
    "VIGENCIA_CERRADA",
    "ARCHIVADA",
    name="estado_version",
    create_type=False,
)
ESTADO_SUGERENCIA = postgresql.ENUM(
    "GENERADA", "ACEPTADA", "CORREGIDA", "DESCARTADA", name="estado_sugerencia", create_type=False
)
ORIGEN_RESPUESTA = postgresql.ENUM(
    "ACEPTADA", "CORREGIDA", "MANUAL", "NIVEL_2", name="origen_respuesta", create_type=False
)
ESTADO_CONOCIMIENTO = postgresql.ENUM(
    "PROPUESTA",
    "PENDIENTE_APROBACION",
    "APROBADA",
    "RECHAZADA",
    "DADA_DE_BAJA",
    name="estado_conocimiento",
    create_type=False,
)
ENUMS = (
    ESTADO_TRABAJO,
    ESTADO_CONSULTA,
    ESTADO_VERSION,
    ESTADO_SUGERENCIA,
    ORIGEN_RESPUESTA,
    ESTADO_CONOCIMIENTO,
)


def upgrade() -> None:
    # Extensiones (docs/04, ADR-008). `vector` también la crea infra/db-init en volúmenes nuevos;
    # acá se repite como red de seguridad idempotente. Si el usuario no puede crearla, falla.
    for extension in EXTENSIONES:
        op.execute(f"CREATE EXTENSION IF NOT EXISTS {extension}")

    # Enums antes que las tablas (valores exactos de docs/04).
    bind = op.get_bind()
    for enum_pg in ENUMS:
        enum_pg.create(bind, checkfirst=False)

    op.create_table(
        "auditoria",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=True),
        sa.Column("fecha_hora", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("ip", postgresql.INET(), nullable=True),
        sa.Column("accion", sa.Text(), nullable=False),
        sa.Column("entidad", sa.Text(), nullable=True),
        sa.Column("entidad_id", sa.Text(), nullable=True),
        sa.Column("valor_anterior", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("valor_nuevo", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auditoria")),
    )
    op.create_table(
        "catalogos",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("padre_id", sa.SmallInteger(), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["padre_id"], ["catalogos.id"], name=op.f("fk_catalogos_padre_id_catalogos")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_catalogos")),
        sa.UniqueConstraint("tipo", "codigo", name=op.f("uq_catalogos_tipo_codigo")),
    )
    op.create_table(
        "modulos",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("en_piloto", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_modulos")),
        sa.UniqueConstraint("codigo", name=op.f("uq_modulos_codigo")),
    )
    op.create_table(
        "parametros",
        sa.Column("clave", sa.Text(), nullable=False),
        sa.Column("valor", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("clave", name=op.f("pk_parametros")),
    )
    op.create_table(
        "perfiles",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("codigo", sa.Text(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column(
            "permisos",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_perfiles")),
        sa.UniqueConstraint("codigo", name=op.f("uq_perfiles_codigo")),
    )
    op.create_table(
        "trabajos",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("ref_id", sa.Uuid(), nullable=False),
        sa.Column("estado", ESTADO_TRABAJO, server_default="PENDIENTE", nullable=False),
        sa.Column("intentos", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("ultimo_error", sa.Text(), nullable=True),
        sa.Column(
            "disponible_desde", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "tipo IN ('INGESTA_DOCUMENTO','INDEXAR_CONOCIMIENTO','DEPURACION')", name=op.f("ck_trabajos_tipo")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trabajos")),
    )
    op.create_table(
        "secciones",
        sa.Column("id", sa.SmallInteger(), nullable=False),
        sa.Column("modulo_id", sa.SmallInteger(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["modulo_id"], ["modulos.id"], name=op.f("fk_secciones_modulo_id_modulos")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_secciones")),
    )
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("id_login", sa.Text(), nullable=False),
        sa.Column("nombre", sa.Text(), nullable=False),
        sa.Column("perfil_id", sa.SmallInteger(), nullable=False),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("ultimo_ingreso", sa.DateTime(timezone=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["perfil_id"], ["perfiles.id"], name=op.f("fk_usuarios_perfil_id_perfiles")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usuarios")),
        sa.UniqueConstraint("id_login", name=op.f("uq_usuarios_id_login")),
    )
    op.create_table(
        "consultas",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("numero", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "fecha_registro", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("fecha_problema", sa.Date(), nullable=False),
        sa.Column("canal_id", sa.SmallInteger(), nullable=False),
        sa.Column("solicitante", sa.Text(), nullable=False),
        sa.Column("area_id", sa.SmallInteger(), nullable=False),
        sa.Column("modulo_id", sa.SmallInteger(), nullable=False),
        sa.Column("texto_original", sa.Text(), nullable=False),
        sa.Column("texto_anonimizado", sa.Text(), nullable=True),
        sa.Column("entidades_detectadas", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("embedding", Vector(DIMENSION_EMBEDDING), nullable=True),
        sa.Column("tipo_sugerido_id", sa.SmallInteger(), nullable=True),
        sa.Column("categoria_sugerida_id", sa.SmallInteger(), nullable=True),
        sa.Column("tipo_final_id", sa.SmallInteger(), nullable=True),
        sa.Column("categoria_final_id", sa.SmallInteger(), nullable=True),
        sa.Column("clasificacion_corregida_por", sa.Uuid(), nullable=True),
        sa.Column("estado", ESTADO_CONSULTA, server_default="ABIERTA", nullable=False),
        sa.Column("operador_id", sa.Uuid(), nullable=False),
        sa.Column("fecha_cierre", sa.DateTime(timezone=True), nullable=True),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "fecha_problema <= CURRENT_DATE", name=op.f("ck_consultas_fecha_problema_no_futura")
        ),
        sa.ForeignKeyConstraint(["area_id"], ["catalogos.id"], name=op.f("fk_consultas_area_id_catalogos")),
        sa.ForeignKeyConstraint(["canal_id"], ["catalogos.id"], name=op.f("fk_consultas_canal_id_catalogos")),
        sa.ForeignKeyConstraint(
            ["categoria_final_id"], ["catalogos.id"], name=op.f("fk_consultas_categoria_final_id_catalogos")
        ),
        sa.ForeignKeyConstraint(
            ["categoria_sugerida_id"],
            ["catalogos.id"],
            name=op.f("fk_consultas_categoria_sugerida_id_catalogos"),
        ),
        sa.ForeignKeyConstraint(
            ["clasificacion_corregida_por"],
            ["usuarios.id"],
            name=op.f("fk_consultas_clasificacion_corregida_por_usuarios"),
        ),
        sa.ForeignKeyConstraint(["modulo_id"], ["modulos.id"], name=op.f("fk_consultas_modulo_id_modulos")),
        sa.ForeignKeyConstraint(
            ["operador_id"], ["usuarios.id"], name=op.f("fk_consultas_operador_id_usuarios")
        ),
        sa.ForeignKeyConstraint(
            ["tipo_final_id"], ["catalogos.id"], name=op.f("fk_consultas_tipo_final_id_catalogos")
        ),
        sa.ForeignKeyConstraint(
            ["tipo_sugerido_id"], ["catalogos.id"], name=op.f("fk_consultas_tipo_sugerido_id_catalogos")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_consultas")),
        sa.UniqueConstraint("numero", name=op.f("uq_consultas_numero")),
    )
    op.create_table(
        "documentos",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("seccion_id", sa.SmallInteger(), nullable=False),
        sa.Column("tipo_documento_id", sa.SmallInteger(), nullable=False),
        sa.Column("titulo", sa.Text(), nullable=False),
        sa.Column("responsable_id", sa.Uuid(), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["responsable_id"], ["usuarios.id"], name=op.f("fk_documentos_responsable_id_usuarios")
        ),
        sa.ForeignKeyConstraint(
            ["seccion_id"], ["secciones.id"], name=op.f("fk_documentos_seccion_id_secciones")
        ),
        sa.ForeignKeyConstraint(
            ["tipo_documento_id"], ["catalogos.id"], name=op.f("fk_documentos_tipo_documento_id_catalogos")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documentos")),
    )
    op.create_table(
        "derivaciones",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("consulta_id", sa.Uuid(), nullable=False),
        sa.Column("area_destino_id", sa.SmallInteger(), nullable=False),
        sa.Column("motivo", sa.Text(), nullable=False),
        sa.Column("fecha_envio", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("fecha_retorno", sa.DateTime(timezone=True), nullable=True),
        sa.Column("respuesta_nivel_2", sa.Text(), nullable=True),
        sa.Column("observacion", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["area_destino_id"], ["catalogos.id"], name=op.f("fk_derivaciones_area_destino_id_catalogos")
        ),
        sa.ForeignKeyConstraint(
            ["consulta_id"], ["consultas.id"], name=op.f("fk_derivaciones_consulta_id_consultas")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_derivaciones")),
    )
    op.create_table(
        "documento_versiones",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("documento_id", sa.Uuid(), nullable=False),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("vigencia_desde", sa.Date(), nullable=False),
        sa.Column("vigencia_hasta", sa.Date(), nullable=True),
        sa.Column("formato", sa.Text(), nullable=False),
        sa.Column("ruta_archivo", sa.Text(), nullable=False),
        sa.Column("hash_sha256", sa.CHAR(length=64), nullable=False),
        sa.Column("estado", ESTADO_VERSION, server_default="CARGADA", nullable=False),
        sa.Column("motivo_revision", sa.Text(), nullable=True),
        sa.Column("metadatos_ocr", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        postgresql.ExcludeConstraint(
            (sa.column("documento_id"), "="),
            (sa.text("daterange(vigencia_desde, vigencia_hasta, '[]')"), "&&"),
            using="gist",
            name=op.f("ex_documento_versiones_vigencia_solapada"),
        ),
        sa.CheckConstraint(
            "formato IN ('pdf','jpg','png','csv','txt')", name=op.f("ck_documento_versiones_formato")
        ),
        sa.CheckConstraint(
            "vigencia_hasta IS NULL OR vigencia_hasta >= vigencia_desde",
            name=op.f("ck_documento_versiones_vigencia"),
        ),
        sa.ForeignKeyConstraint(
            ["documento_id"], ["documentos.id"], name=op.f("fk_documento_versiones_documento_id_documentos")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_documento_versiones")),
        sa.UniqueConstraint("documento_id", "numero", name=op.f("uq_documento_versiones_documento_numero")),
        sa.UniqueConstraint("hash_sha256", name=op.f("uq_documento_versiones_hash_sha256")),
    )
    op.create_table(
        "sugerencias",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("consulta_id", sa.Uuid(), nullable=False),
        sa.Column("texto", sa.Text(), nullable=True),
        sa.Column("confianza", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("sin_informacion", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("version_modelo", sa.Text(), nullable=True),
        sa.Column("modelo_embedding", sa.Text(), nullable=True),
        sa.Column("anonimizacion_ok", sa.Boolean(), nullable=False),
        sa.Column(
            "avisos",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("tokens_entrada", sa.Integer(), nullable=True),
        sa.Column("tokens_salida", sa.Integer(), nullable=True),
        sa.Column("tiempo_ms", sa.Integer(), nullable=True),
        sa.Column("estado", ESTADO_SUGERENCIA, server_default="GENERADA", nullable=False),
        sa.Column("motivo_descarte", sa.Text(), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["consulta_id"], ["consultas.id"], name=op.f("fk_sugerencias_consulta_id_consultas")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sugerencias")),
    )
    op.create_table(
        "fragmentos",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("orden", sa.Integer(), nullable=False),
        sa.Column("pagina", sa.Integer(), nullable=True),
        sa.Column("titulo_seccion", sa.Text(), nullable=True),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column(
            "texto_tsv",
            postgresql.TSVECTOR(),
            sa.Computed("to_tsvector('spanish'::regconfig, texto)", persisted=True),
            nullable=True,
        ),
        sa.Column("embedding", Vector(DIMENSION_EMBEDDING), nullable=True),
        sa.Column("modelo_embedding", sa.Text(), nullable=True),
        sa.Column("activo", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["version_id"],
            ["documento_versiones.id"],
            name=op.f("fk_fragmentos_version_id_documento_versiones"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fragmentos")),
    )
    op.create_index(
        op.f("ix_fragmentos_embedding_hnsw"),
        "fragmentos",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_index(
        op.f("ix_fragmentos_texto_tsv_gin"), "fragmentos", ["texto_tsv"], unique=False, postgresql_using="gin"
    )
    op.create_table(
        "respuestas_finales",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("consulta_id", sa.Uuid(), nullable=False),
        sa.Column("sugerencia_id", sa.Uuid(), nullable=True),
        sa.Column("texto", sa.Text(), nullable=False),
        sa.Column("origen", ORIGEN_RESPUESTA, nullable=False),
        sa.Column("marca_id", sa.SmallInteger(), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.Column("operador_id", sa.Uuid(), nullable=False),
        sa.Column("fecha_envio", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["consulta_id"], ["consultas.id"], name=op.f("fk_respuestas_finales_consulta_id_consultas")
        ),
        sa.ForeignKeyConstraint(
            ["marca_id"], ["catalogos.id"], name=op.f("fk_respuestas_finales_marca_id_catalogos")
        ),
        sa.ForeignKeyConstraint(
            ["operador_id"], ["usuarios.id"], name=op.f("fk_respuestas_finales_operador_id_usuarios")
        ),
        sa.ForeignKeyConstraint(
            ["sugerencia_id"],
            ["sugerencias.id"],
            name=op.f("fk_respuestas_finales_sugerencia_id_sugerencias"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_respuestas_finales")),
        sa.UniqueConstraint("consulta_id", name=op.f("uq_respuestas_finales_consulta_id")),
    )
    op.create_table(
        "conocimiento",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("respuesta_id", sa.Uuid(), nullable=False),
        sa.Column("modulo_id", sa.SmallInteger(), nullable=False),
        sa.Column("pregunta_anonimizada", sa.Text(), nullable=False),
        sa.Column("respuesta", sa.Text(), nullable=False),
        sa.Column("autor_id", sa.Uuid(), nullable=False),
        sa.Column("estado", ESTADO_CONOCIMIENTO, server_default="PENDIENTE_APROBACION", nullable=False),
        sa.Column("aprobador_id", sa.Uuid(), nullable=True),
        sa.Column("fecha_aprobacion", sa.DateTime(timezone=True), nullable=True),
        sa.Column("motivo_rechazo", sa.Text(), nullable=True),
        sa.Column("vigencia_desde", sa.Date(), nullable=True),
        sa.Column("vigencia_hasta", sa.Date(), nullable=True),
        sa.Column("embedding", Vector(DIMENSION_EMBEDDING), nullable=True),
        sa.Column("modelo_embedding", sa.Text(), nullable=True),
        sa.Column("indexado", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "aprobador_id IS NULL OR aprobador_id <> autor_id",
            name=op.f("ck_conocimiento_autor_distinto_aprobador"),
        ),
        sa.ForeignKeyConstraint(
            ["aprobador_id"], ["usuarios.id"], name=op.f("fk_conocimiento_aprobador_id_usuarios")
        ),
        sa.ForeignKeyConstraint(
            ["autor_id"], ["usuarios.id"], name=op.f("fk_conocimiento_autor_id_usuarios")
        ),
        sa.ForeignKeyConstraint(
            ["modulo_id"], ["modulos.id"], name=op.f("fk_conocimiento_modulo_id_modulos")
        ),
        sa.ForeignKeyConstraint(
            ["respuesta_id"],
            ["respuestas_finales.id"],
            name=op.f("fk_conocimiento_respuesta_id_respuestas_finales"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conocimiento")),
        sa.UniqueConstraint("respuesta_id", name=op.f("uq_conocimiento_respuesta_id")),
    )
    op.create_index(
        op.f("ix_conocimiento_embedding_hnsw"),
        "conocimiento",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.create_table(
        "controles_posteriores",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("respuesta_id", sa.Uuid(), nullable=False),
        sa.Column("supervisor_id", sa.Uuid(), nullable=True),
        sa.Column("resultado", sa.Text(), nullable=True),
        sa.Column("observacion", sa.Text(), nullable=True),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "resultado IN ('CORRECTA','CORREGIDA')", name=op.f("ck_controles_posteriores_resultado")
        ),
        sa.ForeignKeyConstraint(
            ["respuesta_id"],
            ["respuestas_finales.id"],
            name=op.f("fk_controles_posteriores_respuesta_id_respuestas_finales"),
        ),
        sa.ForeignKeyConstraint(
            ["supervisor_id"], ["usuarios.id"], name=op.f("fk_controles_posteriores_supervisor_id_usuarios")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_controles_posteriores")),
        sa.UniqueConstraint("respuesta_id", name=op.f("uq_controles_posteriores_respuesta_id")),
    )
    op.create_table(
        "fuentes_citadas",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("sugerencia_id", sa.Uuid(), nullable=False),
        sa.Column("fragmento_id", sa.Uuid(), nullable=True),
        sa.Column("conocimiento_id", sa.Uuid(), nullable=True),
        sa.Column("relevancia", sa.Numeric(precision=4, scale=3), nullable=True),
        sa.Column("citada_por_modelo", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("creado_por", sa.Uuid(), nullable=True),
        sa.Column("modificado_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("modificado_por", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(fragmento_id IS NULL) <> (conocimiento_id IS NULL)",
            name=op.f("ck_fuentes_citadas_fragmento_xor_conocimiento"),
        ),
        sa.ForeignKeyConstraint(
            ["conocimiento_id"],
            ["conocimiento.id"],
            name=op.f("fk_fuentes_citadas_conocimiento_id_conocimiento"),
        ),
        sa.ForeignKeyConstraint(
            ["fragmento_id"], ["fragmentos.id"], name=op.f("fk_fuentes_citadas_fragmento_id_fragmentos")
        ),
        sa.ForeignKeyConstraint(
            ["sugerencia_id"], ["sugerencias.id"], name=op.f("fk_fuentes_citadas_sugerencia_id_sugerencias")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fuentes_citadas")),
    )

    # Auditoría de solo inserción (docs/04, docs/07, principio 7 de CLAUDE.md).
    # 1) GRANT: el rol de la app no puede modificar ni borrar filas. docs/04 indica
    #    `REVOKE UPDATE, DELETE ON auditoria FROM aima_app`; se agrega TRUNCATE. Se condiciona a que
    #    el rol exista (CI o bases de prueba pueden usar otro nombre).
    # 2) Trigger: hoy `aima_app` es superusuario (ADR-008) y los GRANT no lo alcanzan, así que la
    #    garantía efectiva la dan triggers que rechazan UPDATE, DELETE y TRUNCATE para cualquier rol.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aima_app') THEN
                REVOKE UPDATE, DELETE, TRUNCATE ON auditoria FROM aima_app;
            END IF;
        END
        $$;
        """
    )
    op.execute("REVOKE UPDATE, DELETE, TRUNCATE ON auditoria FROM PUBLIC")
    op.execute(
        """
        CREATE FUNCTION auditoria_solo_insercion() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'La tabla auditoria es de solo inserción (% no permitido)', TG_OP
                USING ERRCODE = 'insufficient_privilege';
        END
        $$;
        """
    )
    op.execute(
        "CREATE TRIGGER trg_auditoria_sin_update_delete BEFORE UPDATE OR DELETE ON auditoria "
        "FOR EACH ROW EXECUTE FUNCTION auditoria_solo_insercion()"
    )
    op.execute(
        "CREATE TRIGGER trg_auditoria_sin_truncate BEFORE TRUNCATE ON auditoria "
        "FOR EACH STATEMENT EXECUTE FUNCTION auditoria_solo_insercion()"
    )


def downgrade() -> None:
    op.drop_table("fuentes_citadas")
    op.drop_table("controles_posteriores")
    op.drop_index(
        op.f("ix_conocimiento_embedding_hnsw"),
        table_name="conocimiento",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_table("conocimiento")
    op.drop_table("respuestas_finales")
    op.drop_index(op.f("ix_fragmentos_texto_tsv_gin"), table_name="fragmentos", postgresql_using="gin")
    op.drop_index(
        op.f("ix_fragmentos_embedding_hnsw"),
        table_name="fragmentos",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )
    op.drop_table("fragmentos")
    op.drop_table("sugerencias")
    op.drop_table("documento_versiones")
    op.drop_table("derivaciones")
    op.drop_table("documentos")
    op.drop_table("consultas")
    op.drop_table("usuarios")
    op.drop_table("secciones")
    op.drop_table("trabajos")
    op.drop_table("perfiles")
    op.drop_table("parametros")
    op.drop_table("modulos")
    op.drop_table("catalogos")
    op.drop_table("auditoria")  # DROP TABLE no dispara los triggers de fila ni de TRUNCATE
    op.execute("DROP FUNCTION IF EXISTS auditoria_solo_insercion()")

    bind = op.get_bind()
    for enum_pg in reversed(ENUMS):
        enum_pg.drop(bind, checkfirst=False)
    # Las extensiones no se eliminan: son compartidas (infra/db-init crea `vector`) e idempotentes.
