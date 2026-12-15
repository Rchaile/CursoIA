"""`respuestas_finales`: una respuesta puede descartarse ("No se resolvió") y la consulta tener otra.

La unicidad por consulta pasa a valer solo para la respuesta vigente (`descartada_en IS NULL`).
El `downgrade` falla, sin borrar nada, si alguna consulta ya tiene más de una respuesta.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLA = "respuestas_finales"


def upgrade() -> None:
    op.add_column(TABLA, sa.Column("descartada_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column(TABLA, sa.Column("descartada_por", sa.Uuid(), nullable=True))
    op.add_column(TABLA, sa.Column("motivo_descarte", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_respuestas_finales_descartada_por_usuarios", TABLA, "usuarios", ["descartada_por"], ["id"]
    )
    op.drop_constraint("uq_respuestas_finales_consulta_id", TABLA, type_="unique")
    op.create_index(
        "uq_respuestas_finales_vigente",
        TABLA,
        ["consulta_id"],
        unique=True,
        postgresql_where=sa.text("descartada_en IS NULL"),
    )


def downgrade() -> None:
    op.create_unique_constraint("uq_respuestas_finales_consulta_id", TABLA, ["consulta_id"])
    op.drop_index("uq_respuestas_finales_vigente", table_name=TABLA)
    op.drop_constraint("fk_respuestas_finales_descartada_por_usuarios", TABLA, type_="foreignkey")
    op.drop_column(TABLA, "motivo_descarte")
    op.drop_column(TABLA, "descartada_por")
    op.drop_column(TABLA, "descartada_en")
