"""Índice parcial de la cola de trabajos (T-13, docs/04 "Índices pendientes").

`trabajos (disponible_desde) WHERE estado = 'PENDIENTE'`: lo usa `tomar_siguiente`
(`ORDER BY disponible_desde ... FOR UPDATE SKIP LOCKED`).

`fragmentos (version_id)` (T-13 / T-17) queda para T-17: su modelo es de `documentacion`.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_trabajos_disponible_desde_pendientes",
        "trabajos",
        ["disponible_desde"],
        unique=False,
        postgresql_where=sa.text("estado = 'PENDIENTE'"),
    )


def downgrade() -> None:
    op.drop_index("ix_trabajos_disponible_desde_pendientes", table_name="trabajos")
