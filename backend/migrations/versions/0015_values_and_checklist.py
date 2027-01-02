"""stars for the school's values, finished follow-ups, the teachers' checklist, and who uses the portal

Revision ID: 0015
Revises: 0014
Create Date: 2027-01-01 12:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("behavior", "classwork")
VALUES = ("grace", "respect", "responsibility", "excellence", "patience", "brotherhood")


def _reasons(allowed: tuple[str, ...]) -> None:
    name = op.f("ck_star_awards_star_reason")
    op.drop_constraint(name, "star_awards", type_="check")
    op.create_check_constraint(name, "star_awards", sa.column("reason").in_(allowed))


def upgrade() -> None:
    _reasons((*VALUES, *OLD))
    op.create_table(
        "follow_ups_done",
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=True),
        sa.Column("done_by", sa.BigInteger(), nullable=True),
        sa.Column("done_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["done_by"], ["users.id"], name=op.f("fk_follow_ups_done_done_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("fk_follow_ups_done_student_id_students"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("student_id", name=op.f("pk_follow_ups_done")),
    )
    op.create_table(
        "checklist_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("since", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_checklist_items")),
    )
    op.create_table(
        "checklist_ticks",
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("teacher_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["checklist_items.id"],
            name=op.f("fk_checklist_ticks_item_id_checklist_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["teacher_id"], ["users.id"], name=op.f("fk_checklist_ticks_teacher_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("item_id", "teacher_id", "day", name=op.f("pk_checklist_ticks")),
    )

    op.create_table(
        "portal_visits",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("visits", sa.Integer(), nullable=False),
        sa.Column("last_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_portal_visits_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "day", name=op.f("pk_portal_visits")),
    )
    op.create_table(
        "portal_settings",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("miss_you_days", sa.Integer(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_portal_settings_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_portal_settings")),
    )
    # A start: when each person who is still logged in was last here.
    op.execute(
        "INSERT INTO portal_visits (user_id, day, visits, last_at) "
        "SELECT user_id, (max(last_used_at) AT TIME ZONE 'America/Los_Angeles')::date, 1, max(last_used_at) "
        "FROM sessions GROUP BY user_id"
    )


def downgrade() -> None:
    op.drop_table("portal_settings")
    op.drop_table("portal_visits")
    op.drop_table("checklist_ticks")
    op.drop_table("checklist_items")
    op.drop_table("follow_ups_done")
    op.execute(
        sa.text("UPDATE star_awards SET reason = 'behavior' WHERE reason IN :v").bindparams(
            sa.bindparam("v", VALUES, expanding=True)
        )
    )
    _reasons(OLD)
