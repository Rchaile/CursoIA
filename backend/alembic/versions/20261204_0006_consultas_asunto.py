"""`consultas.asunto`: título corto de la consulta para la bandeja (solo anonimizado).

Sin backfill: las filas anteriores quedan con `asunto` NULL.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("consultas", sa.Column("asunto", sa.String(length=120), nullable=True))


def downgrade() -> None:
    op.drop_column("consultas", "asunto")
