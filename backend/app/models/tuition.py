"""Tuition: what each family owes per month or quarter, and the payments the Principal records.
Money is whole cents. The app only tracks payments; it never moves money."""

from datetime import date, datetime

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Identity, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import PaymentMethod, TuitionPlan, db_enum


class TuitionSettings(Base):
    """One row (id 1), created when the Principal first saves the fees. No row = tuition is off."""

    __tablename__ = "tuition_settings"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    monthly_cents: Mapped[int]
    quarterly_cents: Mapped[int]
    sibling_discount_percent: Mapped[int]  # off the fee of every child after the first
    free_from_child: Mapped[int | None]  # 4 = the fourth child and any after are free; None = nobody is
    due_day: Mapped[int]
    first_month: Mapped[date]
    last_month: Mapped[date]
    remind_days_before: Mapped[int]  # families paying monthly
    remind_days_before_quarterly: Mapped[int]
    reminders_on: Mapped[bool]
    instructions: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("sibling_discount_percent BETWEEN 0 AND 100", name="discount_range"),
        CheckConstraint("free_from_child >= 2", name="free_from_second_child_on"),
        CheckConstraint("due_day BETWEEN 1 AND 28", name="due_day_range"),
        CheckConstraint("last_month >= first_month", name="month_order"),
    )


class FamilyPlan(Base):
    """How a family's children are paid for, unless a child has its own plan. No row = monthly."""

    __tablename__ = "family_plans"

    family_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    plan: Mapped[TuitionPlan] = mapped_column(db_enum(TuitionPlan, "tuition_plan"))


class StudentPlan(Base):
    """A child paid for differently from what its family's row says. Only families that mix plans have these."""

    __tablename__ = "student_plans"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    plan: Mapped[TuitionPlan] = mapped_column(db_enum(TuitionPlan, "student_plan"))


class FamilyParents(Base):
    """Both parents' names, as the Principal's payment list gives them. An account has one name, but either
    parent may be the one who pays."""

    __tablename__ = "family_parents"

    family_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    father: Mapped[str] = mapped_column(String(160))
    mother: Mapped[str] = mapped_column(String(160))


class ReceiptAddress(Base):
    """A parent's home address, if they want it on their receipts. Nobody else sees it."""

    __tablename__ = "receipt_addresses"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    address: Mapped[str] = mapped_column(String(300))


class TuitionCharge(Base):
    """What one family owes for one month or quarter. A family that mixes plans has a bill for each plan."""

    __tablename__ = "tuition_charges"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    plan: Mapped[TuitionPlan] = mapped_column(db_enum(TuitionPlan, "charge_plan"))
    label: Mapped[str] = mapped_column(String(60))
    period_start: Mapped[date]
    period_end: Mapped[date]
    due_date: Mapped[date]
    children: Mapped[int]
    child_names: Mapped[str | None] = mapped_column(Text)  # as they were when it was billed
    # The children it's for. None on bills made before a child could have its own plan: the whole family.
    child_ids: Mapped[list[int] | None] = mapped_column(ARRAY(BigInteger))
    amount_cents: Mapped[int]
    full_cents: Mapped[int | None]  # what it would be without the family discount
    # Set once the Principal edits the amount, so automatic updates leave it alone.
    locked: Mapped[bool] = mapped_column(server_default=text("false"))
    reminded_before_at: Mapped[datetime | None]
    reminded_due_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        UniqueConstraint("family_id", "plan", "period_start"),
        CheckConstraint("amount_cents >= 0", name="amount_not_negative"),
    )


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    charge_id: Mapped[int] = mapped_column(ForeignKey("tuition_charges.id", ondelete="RESTRICT"), index=True)
    amount_cents: Mapped[int]
    method: Mapped[PaymentMethod] = mapped_column(db_enum(PaymentMethod, "payment_method"))
    paid_on: Mapped[date]
    note: Mapped[str | None] = mapped_column(String(200))
    recorded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (CheckConstraint("amount_cents > 0", name="amount_positive"),)
