"""the value of the week, stars from home, and thanks to teachers

Revision ID: 0017
Revises: 0016
Create Date: 2027-01-01 18:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

REASONS = (
    "grace", "respect", "responsibility", "excellence", "patience", "brotherhood", "behavior", "classwork",
)  # fmt: skip


def _value(nullable: bool) -> sa.Column:
    kind = sa.Enum(*REASONS, name="star_reason", native_enum=False, create_constraint=True, length=20)
    return sa.Column("value", kind, nullable=nullable)


def upgrade() -> None:
    op.create_table(
        "value_weeks",
        sa.Column("sunday", sa.Date(), nullable=False),
        _value(True),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.PrimaryKeyConstraint("sunday", name=op.f("pk_value_weeks")),
    )
    op.create_table(
        "home_stars",
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        _value(False),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("fk_home_stars_student_id_students"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("student_id", "day", "value", name=op.f("pk_home_stars")),
    )
    op.create_table(
        "teacher_thanks",
        sa.Column("teacher_id", sa.BigInteger(), nullable=False),
        sa.Column("family_id", sa.BigInteger(), nullable=False),
        sa.Column("sunday", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["family_id"], ["users.id"], name=op.f("fk_teacher_thanks_family_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["teacher_id"], ["users.id"], name=op.f("fk_teacher_thanks_teacher_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("teacher_id", "family_id", "sunday", name=op.f("pk_teacher_thanks")),
    )


def downgrade() -> None:
    op.drop_table("teacher_thanks")
    op.drop_table("home_stars")
    op.drop_table("value_weeks")
