"""Tabla `sesiones` del módulo seguridad (T-08): revocación persistente de la cookie de sesión.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sesiones",
        sa.Column("sid", sa.Uuid(), nullable=False),
        sa.Column("usuario_id", sa.Uuid(), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revocada_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("motivo_revocacion", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "motivo_revocacion IS NULL OR motivo_revocacion IN "
            "('LOGOUT', 'INACTIVO_INSTITUCIONAL', 'USUARIO_DESACTIVADO', 'PERFIL_INVALIDO')",
            name=op.f("ck_sesiones_motivo_revocacion"),
        ),
        sa.CheckConstraint(
            "(revocada_en IS NULL) = (motivo_revocacion IS NULL)",
            name=op.f("ck_sesiones_revocacion_completa"),
        ),
        sa.ForeignKeyConstraint(
            ["usuario_id"], ["usuarios.id"], name=op.f("fk_sesiones_usuario_id_usuarios")
        ),
        sa.PrimaryKeyConstraint("sid", name=op.f("pk_sesiones")),
    )
    op.create_index("ix_sesiones_usuario_id", "sesiones", ["usuario_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sesiones_usuario_id", table_name="sesiones")
    op.drop_table("sesiones")
