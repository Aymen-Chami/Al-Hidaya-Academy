"""a short note on "Other" attendance marks

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-29 23:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("attendance_records", sa.Column("note", sa.String(length=100), nullable=True))
    op.create_check_constraint(
        op.f("ck_attendance_records_note_only_on_other"), "attendance_records", "note IS NULL OR status = 'other'"
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_attendance_records_note_only_on_other"), "attendance_records", type_="check")
    op.drop_column("attendance_records", "note")
