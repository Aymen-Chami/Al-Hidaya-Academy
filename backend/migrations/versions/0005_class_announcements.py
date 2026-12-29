"""announcements to one class, and corrections

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-29 21:30:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("announcements", sa.Column("class_id", sa.BigInteger(), nullable=True))
    op.add_column("announcements", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    # Deleting a class deletes its announcements: without the class they would read as school-wide.
    op.create_foreign_key(
        op.f("fk_announcements_class_id_classes"), "announcements", "classes", ["class_id"], ["id"], ondelete="CASCADE"
    )


def downgrade() -> None:
    op.execute("DELETE FROM announcements WHERE class_id IS NOT NULL")
    op.drop_constraint(op.f("fk_announcements_class_id_classes"), "announcements", type_="foreignkey")
    op.drop_column("announcements", "updated_at")
    op.drop_column("announcements", "class_id")
