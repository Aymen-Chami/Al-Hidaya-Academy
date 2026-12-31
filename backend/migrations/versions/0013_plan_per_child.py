"""a plan for each child, so a family can mix monthly and quarterly, and free children

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-31 18:00:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "student_plans",
        sa.Column("student_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "plan",
            sa.Enum("monthly", "quarterly", name="student_plan", native_enum=False, create_constraint=True, length=20),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["student_id"], ["students.id"], name=op.f("fk_student_plans_student_id_students"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("student_id", name=op.f("pk_student_plans")),
    )
    op.add_column("tuition_settings", sa.Column("free_from_child", sa.Integer(), nullable=True))
    op.create_check_constraint(
        op.f("ck_tuition_settings_free_from_second_child_on"), "tuition_settings", "free_from_child >= 2"
    )
    op.add_column("tuition_charges", sa.Column("child_ids", postgresql.ARRAY(sa.BigInteger()), nullable=True))
    op.add_column("tuition_charges", sa.Column("full_cents", sa.Integer(), nullable=True))
    op.drop_constraint(op.f("uq_tuition_charges_family_id_period_start"), "tuition_charges", type_="unique")
    op.create_unique_constraint(
        op.f("uq_tuition_charges_family_id_plan_period_start"), "tuition_charges", ["family_id", "plan", "period_start"]
    )


def downgrade() -> None:
    op.drop_constraint(op.f("uq_tuition_charges_family_id_plan_period_start"), "tuition_charges", type_="unique")
    op.create_unique_constraint(
        op.f("uq_tuition_charges_family_id_period_start"), "tuition_charges", ["family_id", "period_start"]
    )
    op.drop_column("tuition_charges", "full_cents")
    op.drop_column("tuition_charges", "child_ids")
    op.drop_constraint(op.f("ck_tuition_settings_free_from_second_child_on"), "tuition_settings", type_="check")
    op.drop_column("tuition_settings", "free_from_child")
    op.drop_table("student_plans")
