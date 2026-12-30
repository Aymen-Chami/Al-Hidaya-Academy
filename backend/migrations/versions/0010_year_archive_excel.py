"""the yearly reset also saves an Excel copy

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-30 00:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Years saved before this have a PDF only.
    op.add_column("year_archives", sa.Column("xlsx", sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column("year_archives", "xlsx")
