from datetime import date
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.models.enums import PaymentMethod, TuitionPlan
from app.schemas.common import Schema

Cents = Annotated[int, Field(ge=0, le=10_000_000)]


class TuitionSettingsIn(Schema):
    monthly_cents: Cents
    quarterly_cents: Cents
    sibling_discount_percent: Annotated[int, Field(ge=0, le=100)]
    free_from_child: Annotated[int, Field(ge=2, le=20)] | None = None  # None = nobody is free
    due_day: Annotated[int, Field(ge=1, le=28)]
    first_month: date
    last_month: date
    remind_days_before: Annotated[int, Field(ge=1, le=14)]  # monthly families
    remind_days_before_quarterly: Annotated[int, Field(ge=1, le=14)]
    reminders_on: bool
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""

    @model_validator(mode="after")
    def _months(self) -> Self:
        self.first_month, self.last_month = self.first_month.replace(day=1), self.last_month.replace(day=1)
        if not self.first_month <= self.last_month or (self.last_month - self.first_month).days > 366:
            raise ValueError("The last month must come after the first, within a year")
        return self


class TuitionSettingsOut(TuitionSettingsIn):
    pass


class PlanIn(Schema):
    plan: TuitionPlan


class SettingsEffectOut(Schema):
    """What saving the fees would do to bills, counted without saving."""

    added: int
    changed: int
    removed: int
    before_cents: int  # all bills together
    after_cents: int


class BilledChildOut(Schema):
    id: int
    first_name: str
    last_name: str
    plan: TuitionPlan
    # Set while a bill on the other plan still covers this child: the plan starts on this day.
    plan_starts: date | None


class BilledFamilyOut(Schema):
    id: int
    first_name: str
    last_name: str
    email: str
    father: str | None
    mother: str | None
    children: list[BilledChildOut]


class BilledFamiliesOut(Schema):
    families: list[BilledFamilyOut]
    children_without_family: int


class AmountIn(Schema):
    amount_cents: Cents


class PaymentIn(Schema):
    amount_cents: Annotated[int, Field(gt=0, le=10_000_000)]
    method: PaymentMethod
    paid_on: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class NoticeIn(Schema):
    """A parent says they sent this."""

    amount_cents: Annotated[int, Field(gt=0, le=10_000_000)]
    method: PaymentMethod
    sent_on: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None


class NoticeOut(NoticeIn):
    id: int


class PaymentOut(Schema):
    id: int
    amount_cents: int
    method: PaymentMethod
    paid_on: date


class PaymentStaffOut(PaymentOut):
    note: str | None


class ChargeOut(Schema):
    id: int
    plan: TuitionPlan
    label: str
    due_date: date
    children: int
    child_names: str | None
    amount_cents: int
    discount_cents: int  # what the family discount takes off
    paid_cents: int
    balance_cents: int
    status: Literal["paid", "partial", "due", "overdue", "waived"]
    payments: list[PaymentOut]
    notice: NoticeOut | None  # sent, says the parent; not confirmed yet


class FamilyContact(Schema):
    id: int
    first_name: str
    last_name: str
    email: str
    phone: str | None
    father: str | None
    mother: str | None


class ReportChargeOut(ChargeOut):
    family: FamilyContact
    payments: list[PaymentStaffOut]


class TuitionReportOut(Schema):
    label: str
    configured: bool
    billed_cents: int
    paid_cents: int
    balance_cents: int
    by_method: dict[PaymentMethod, int]
    charges: list[ReportChargeOut]
    reported_elsewhere: list[ReportChargeOut]  # parents say they paid these; billed for another period


class ReceiptAddressIn(Schema):
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]  # empty removes it


class MyPaymentsOut(Schema):
    instructions: str
    receipt_address: str
    charges: list[ChargeOut]


class ImportedPaymentOut(Schema):
    row: int
    student: str
    parent: str
    status: Literal["recorded", "already", "unpaid", "problem"]
    label: str | None
    amount_cents: int | None
    method: PaymentMethod | None
    paid_on: date | None
    detail: str | None
    plan: TuitionPlan | None  # the child changes to this plan
    account: Literal["created", "linked"] | None


class PaymentImportOut(Schema):
    saved: bool
    recorded: int
    recorded_cents: int
    rows: list[ImportedPaymentOut]
