"""safety information, announcements, removal requests, treasurer role, login codes

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-29 19:54:37.006305

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ROLES = ("family", "teacher", "management", "principal")
PURPOSES = ("signup", "password_reset")


def _set_values(table: str, column: str, name: str, values: tuple[str, ...]) -> None:
    """Enums are CHECK constraints here, so a new value means replacing the constraint."""
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    listed = ", ".join(f"'{v}'" for v in values)
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, f"{column} IN ({listed})")


def upgrade() -> None:
    _set_values("users", "role", "user_role", (*ROLES, "treasurer"))
    _set_values("email_codes", "purpose", "code_purpose", (*PURPOSES, "login"))
    op.create_table(
        "announcements",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "audience",
            sa.Enum(
                "families",
                "staff",
                "everyone",
                name="announcement_audience",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("author_id", sa.BigInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["author_id"], ["users.id"], name=op.f("fk_announcements_author_id_users"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_announcements")),
    )
    op.create_table(
        "student_safety",
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column("allergies", sa.Text(), nullable=False),
        sa.Column("contact1_name", sa.String(length=120), nullable=False),
        sa.Column("contact1_phone", sa.String(length=40), nullable=False),
        sa.Column("contact2_name", sa.String(length=120), nullable=False),
        sa.Column("contact2_phone", sa.String(length=40), nullable=False),
        sa.Column("pickup", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("fk_student_safety_student_id_students"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("student_id", name=op.f("pk_student_safety")),
    )
    op.add_column("students", sa.Column("removal_requested_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    # A treasurer falls back to an ordinary account rather than keeping more access than intended.
    op.execute("UPDATE users SET role = 'family' WHERE role = 'treasurer'")
    op.execute("DELETE FROM email_codes WHERE purpose = 'login'")
    _set_values("users", "role", "user_role", ROLES)
    _set_values("email_codes", "purpose", "code_purpose", PURPOSES)
    op.drop_column("students", "removal_requested_at")
    op.drop_table("student_safety")
    op.drop_table("announcements")
