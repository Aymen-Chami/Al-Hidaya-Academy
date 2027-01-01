"""What families do besides classes: absences, the calendar, homework, event sign-ups and "I paid";
teachers' hours; and what the reports remember."""

from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import EventKind, ItemKind, PaymentMethod, StarReason, db_enum


class AbsenceReport(Base):
    """A parent said a child won't come. On the day it becomes an "Other" mark in each of their classes."""

    __tablename__ = "absence_reports"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    day: Mapped[date]
    note: Mapped[str] = mapped_column(String(100))
    reported_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    applied_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (UniqueConstraint("student_id", "day"),)


class SchoolEvent(Base):
    __tablename__ = "school_events"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[EventKind] = mapped_column(db_enum(EventKind, "event_kind"))
    title: Mapped[str] = mapped_column(String(120))
    first_day: Mapped[date]
    last_day: Mapped[date]
    details: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (CheckConstraint("last_day >= first_day", name="day_order"),)


class HomeworkDone(Base):
    """A family ticked one newsletter's homework for one child."""

    __tablename__ = "homework_done"

    newsletter_id: Mapped[int] = mapped_column(ForeignKey("newsletters.id", ondelete="CASCADE"), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ValueWeek(Base):
    """What the Principal set for a Sunday's value of the week. Without a row or a value, the six take turns."""

    __tablename__ = "value_weeks"

    sunday: Mapped[date] = mapped_column(primary_key=True)
    value: Mapped[StarReason | None] = mapped_column(db_enum(StarReason, "star_reason"))
    note: Mapped[str | None] = mapped_column(String(300))


class HomeStar(Base):
    """A parent saw the value at home: one per child, value and day. Never counted in stars or points."""

    __tablename__ = "home_stars"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    value: Mapped[StarReason] = mapped_column(db_enum(StarReason, "star_reason"), primary_key=True)


class TeacherThanks(Base):
    """A family thanked a teacher, once a week at most."""

    __tablename__ = "teacher_thanks"

    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    family_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    sunday: Mapped[date] = mapped_column(primary_key=True)
    created_at: Mapped[datetime]


class PaymentNotice(Base):
    """A parent said they sent a payment. Recording a payment for the charge, or rejecting it, removes it."""

    __tablename__ = "payment_notices"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    charge_id: Mapped[int] = mapped_column(ForeignKey("tuition_charges.id", ondelete="CASCADE"), unique=True)
    amount_cents: Mapped[int]
    method: Mapped[PaymentMethod] = mapped_column(db_enum(PaymentMethod, "notice_method"))
    sent_on: Mapped[date]
    note: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (CheckConstraint("amount_cents > 0", name="amount_positive"),)


class EventSheet(Base):
    """A sign-up sheet for one event: what's needed, and who offered what."""

    __tablename__ = "event_sheets"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    details: Mapped[str] = mapped_column(Text)
    day: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SheetItem(Base):
    """One line of a sheet: a way to help, or something to bring, and how many people it needs."""

    __tablename__ = "sheet_items"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("event_sheets.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    kind: Mapped[ItemKind] = mapped_column(db_enum(ItemKind, "item_kind"))
    name: Mapped[str] = mapped_column(String(120))
    spots: Mapped[int]

    __table_args__ = (CheckConstraint("spots BETWEEN 1 AND 100", name="spots_range"),)


class SheetSignup(Base):
    __tablename__ = "sheet_signups"

    item_id: Mapped[int] = mapped_column(ForeignKey("sheet_items.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    note: Mapped[str] = mapped_column(String(100))  # "Fruit salad"
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class TimesheetAccess(Base):
    """The Principal turned timesheets on for this teacher. Turning them off keeps what was entered."""

    __tablename__ = "timesheet_access"

    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)


class TimeEntry(Base):
    __tablename__ = "time_entries"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    day: Mapped[date]
    minutes: Mapped[int]
    note: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        CheckConstraint("minutes BETWEEN 1 AND 1440", name="minutes_range"),
        Index("ix_time_entries_teacher_day", "teacher_id", "day"),
    )


class TeacherPay(Base):
    """What the Principal pays one teacher for one month. While it's there, the month's hours are closed."""

    __tablename__ = "teacher_pay"

    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True)
    month: Mapped[date] = mapped_column(primary_key=True)  # its first day
    minutes: Mapped[int]  # the hours it was based on
    amount_cents: Mapped[int]
    paid_on: Mapped[date | None]
    note: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        CheckConstraint("amount_cents >= 0", name="amount_not_negative"),
        CheckConstraint("extract(day from month) = 1", name="first_of_month"),
    )


class FollowUpSettings(Base):
    """One row (id 1): when a child appears on the follow-up list. No row = the defaults."""

    __tablename__ = "follow_up_settings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    absences_in_row: Mapped[int]
    low_rate_percent: Mapped[int]

    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)


class FollowUpDone(Base):
    """Someone talked with this child's family. The child leaves the follow-up list until they're absent
    again after `day`."""

    __tablename__ = "follow_ups_done"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date]
    note: Mapped[str | None] = mapped_column(String(300))
    done_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    done_at: Mapped[datetime]


class PortalVisit(Base):
    """One row per person and day they opened the portal."""

    __tablename__ = "portal_visits"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    visits: Mapped[int]
    last_at: Mapped[datetime]


class PortalSettings(Base):
    """One row (id 1): after how many days away parents get a friendly email. No row or no days = none."""

    __tablename__ = "portal_settings"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    miss_you_days: Mapped[int | None]

    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)


class ChecklistItem(Base):
    """Something the Principal wants every teacher to do after class, besides what the app can see itself."""

    __tablename__ = "checklist_items"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    since: Mapped[date]  # not expected on earlier days


class ChecklistTick(Base):
    __tablename__ = "checklist_ticks"

    item_id: Mapped[int] = mapped_column(ForeignKey("checklist_items.id", ondelete="CASCADE"), primary_key=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)


class EnrollmentChange(Base):
    """A child started or stopped being in the school (approved in any class). Kept after the child is
    deleted, so it has no link to them. `counted` is false for the starting list and the yearly reset."""

    __tablename__ = "enrollment_changes"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    student_id: Mapped[int] = mapped_column(BigInteger, index=True)
    day: Mapped[date]
    joined: Mapped[bool]
    counted: Mapped[bool] = mapped_column(server_default=text("true"))
