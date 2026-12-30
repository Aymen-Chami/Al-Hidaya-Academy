"""what a receipt needs for an expense claim: the children and the parent's address

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-30 05:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "receipt_addresses",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("address", sa.String(length=300), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_receipt_addresses_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_receipt_addresses")),
    )
    # Bills made before this don't say which children; receipts then use the family's children if the number fits.
    op.add_column("tuition_charges", sa.Column("child_names", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tuition_charges", "child_names")
    op.drop_table("receipt_addresses")
