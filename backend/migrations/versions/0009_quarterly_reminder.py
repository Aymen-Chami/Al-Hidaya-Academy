"""quarterly families can be reminded earlier than monthly ones

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29 23:55:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tuition_settings", sa.Column("remind_days_before_quarterly", sa.Integer(), nullable=True))
    # Nothing changes for anyone until the Principal picks another number.
    op.execute("UPDATE tuition_settings SET remind_days_before_quarterly = remind_days_before")
    op.alter_column("tuition_settings", "remind_days_before_quarterly", nullable=False)


def downgrade() -> None:
    op.drop_column("tuition_settings", "remind_days_before_quarterly")
