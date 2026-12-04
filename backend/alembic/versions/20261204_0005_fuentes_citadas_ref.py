"""`fuentes_citadas.ref`: referencia (F1/C1) con que la fuente fue al prompt (T-19).

Sin backfill: las filas anteriores quedan con `ref` NULL.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("fuentes_citadas", sa.Column("ref", sa.String(length=8), nullable=True))
    op.create_check_constraint("ref_formato", "fuentes_citadas", "ref IS NULL OR ref ~ '^[FC][0-9]+$'")


def downgrade() -> None:
    op.drop_constraint("ref_formato", "fuentes_citadas", type_="check")
    op.drop_column("fuentes_citadas", "ref")
