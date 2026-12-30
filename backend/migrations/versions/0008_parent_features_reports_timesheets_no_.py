"""parent features, reports, timesheets, no treasurer

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-29 22:29:44.326843

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ROLES = ("family", "teacher", "management", "principal")


def _set_roles(roles: tuple[str, ...]) -> None:
    name = op.f("ck_users_user_role")
    op.drop_constraint(name, "users", type_="check")
    op.create_check_constraint(name, "users", "role IN ({})".format(", ".join(f"'{r}'" for r in roles)))


def upgrade() -> None:
    # The Principal handles tuition now. Treasurer accounts stay, as ordinary family accounts.
    op.execute("UPDATE users SET role = 'family' WHERE role = 'treasurer'")
    _set_roles(ROLES)
    op.create_table(
        "enrollment_changes",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("joined", sa.Boolean(), nullable=False),
        sa.Column("counted", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_enrollment_changes")),
    )
    op.create_index(op.f("ix_enrollment_changes_student_id"), "enrollment_changes", ["student_id"], unique=False)
    op.create_table(
        "event_sheets",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_sheets")),
    )
    op.create_table(
        "follow_up_settings",
        sa.Column("id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("absences_in_row", sa.Integer(), nullable=False),
        sa.Column("low_rate_percent", sa.Integer(), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_follow_up_settings_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_follow_up_settings")),
    )
    op.create_table(
        "school_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "kind",
            sa.Enum(
                "no_class", "exam", "event", name="event_kind", native_enum=False, create_constraint=True, length=20
            ),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column("details", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("last_day >= first_day", name=op.f("ck_school_events_day_order")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_school_events")),
    )
    op.create_table(
        "sheet_items",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("sheet_id", sa.BigInteger(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "kind",
            sa.Enum("help", "bring", name="item_kind", native_enum=False, create_constraint=True, length=20),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("spots", sa.Integer(), nullable=False),
        sa.CheckConstraint("spots BETWEEN 1 AND 100", name=op.f("ck_sheet_items_spots_range")),
        sa.ForeignKeyConstraint(
            ["sheet_id"], ["event_sheets.id"], name=op.f("fk_sheet_items_sheet_id_event_sheets"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sheet_items")),
    )
    op.create_index(op.f("ix_sheet_items_sheet_id"), "sheet_items", ["sheet_id"], unique=False)
    op.create_table(
        "teacher_pay",
        sa.Column("teacher_id", sa.BigInteger(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=200), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount_cents >= 0", name=op.f("ck_teacher_pay_amount_not_negative")),
        sa.CheckConstraint("extract(day from month) = 1", name=op.f("ck_teacher_pay_first_of_month")),
        sa.ForeignKeyConstraint(
            ["teacher_id"], ["users.id"], name=op.f("fk_teacher_pay_teacher_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("teacher_id", "month", name=op.f("pk_teacher_pay")),
    )
    op.create_table(
        "time_entries",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("teacher_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("minutes", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("minutes BETWEEN 1 AND 1440", name=op.f("ck_time_entries_minutes_range")),
        sa.ForeignKeyConstraint(
            ["teacher_id"], ["users.id"], name=op.f("fk_time_entries_teacher_id_users"), ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_time_entries")),
    )
    op.create_index("ix_time_entries_teacher_day", "time_entries", ["teacher_id", "day"], unique=False)
    op.create_table(
        "timesheet_access",
        sa.Column("teacher_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["teacher_id"], ["users.id"], name=op.f("fk_timesheet_access_teacher_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("teacher_id", name=op.f("pk_timesheet_access")),
    )
    op.create_table(
        "absence_reports",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("note", sa.String(length=100), nullable=False),
        sa.Column("reported_by", sa.BigInteger(), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["reported_by"], ["users.id"], name=op.f("fk_absence_reports_reported_by_users"), ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("fk_absence_reports_student_id_students"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_absence_reports")),
        sa.UniqueConstraint("student_id", "day", name=op.f("uq_absence_reports_student_id_day")),
    )
    op.create_table(
        "payment_notices",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("charge_id", sa.BigInteger(), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "cash",
                "zelle",
                "paypal",
                "card",
                "check",
                "other",
                name="notice_method",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("sent_on", sa.Date(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("amount_cents > 0", name=op.f("ck_payment_notices_amount_positive")),
        sa.ForeignKeyConstraint(
            ["charge_id"],
            ["tuition_charges.id"],
            name=op.f("fk_payment_notices_charge_id_tuition_charges"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_notices")),
        sa.UniqueConstraint("charge_id", name=op.f("uq_payment_notices_charge_id")),
    )
    op.create_table(
        "sheet_signups",
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("note", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["item_id"], ["sheet_items.id"], name=op.f("fk_sheet_signups_item_id_sheet_items"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sheet_signups_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("item_id", "user_id", name=op.f("pk_sheet_signups")),
    )
    op.create_table(
        "homework_done",
        sa.Column("newsletter_id", sa.BigInteger(), nullable=False),
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["newsletter_id"],
            ["newsletters.id"],
            name=op.f("fk_homework_done_newsletter_id_newsletters"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("fk_homework_done_student_id_students"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("newsletter_id", "student_id", name=op.f("pk_homework_done")),
    )
    op.add_column("school_info", sa.Column("first_day", sa.Date(), nullable=True))
    op.add_column("school_info", sa.Column("last_day", sa.Date(), nullable=True))


def downgrade() -> None:
    _set_roles((*ROLES, "treasurer"))
    op.drop_column("school_info", "last_day")
    op.drop_column("school_info", "first_day")
    op.drop_table("homework_done")
    op.drop_table("sheet_signups")
    op.drop_table("payment_notices")
    op.drop_table("absence_reports")
    op.drop_table("timesheet_access")
    op.drop_index("ix_time_entries_teacher_day", table_name="time_entries")
    op.drop_table("time_entries")
    op.drop_table("teacher_pay")
    op.drop_index(op.f("ix_sheet_items_sheet_id"), table_name="sheet_items")
    op.drop_table("sheet_items")
    op.drop_table("school_events")
    op.drop_table("follow_up_settings")
    op.drop_table("event_sheets")
    op.drop_index(op.f("ix_enrollment_changes_student_id"), table_name="enrollment_changes")
    op.drop_table("enrollment_changes")
