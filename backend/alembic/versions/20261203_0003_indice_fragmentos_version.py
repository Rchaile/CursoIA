"""Índice de fragmentos por versión (T-17, docs/04 "Índices pendientes").

`fragmentos (version_id)`: lo usan el recuperador (filtro `version_id IN versiones vigentes`) y la
ingesta/baja de versiones (activar o desactivar los fragmentos de una versión).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-03
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_fragmentos_version_id", "fragmentos", ["version_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_fragmentos_version_id", table_name="fragmentos")
