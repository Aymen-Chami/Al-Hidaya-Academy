"""both parents' names, so a payment can be matched to a family by either one

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-30 04:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "family_parents",
        sa.Column("family_id", sa.BigInteger(), nullable=False),
        sa.Column("father", sa.String(length=160), nullable=False),
        sa.Column("mother", sa.String(length=160), nullable=False),
        sa.ForeignKeyConstraint(
            ["family_id"], ["users.id"], name=op.f("fk_family_parents_family_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("family_id", name=op.f("pk_family_parents")),
    )


def downgrade() -> None:
    op.drop_table("family_parents")
