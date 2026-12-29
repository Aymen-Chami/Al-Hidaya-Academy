"""details shown on the public front page

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-29 22:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "school_info",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("class_times", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("contact", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_school_info_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school_info")),
    )


def downgrade() -> None:
    op.drop_table("school_info")
