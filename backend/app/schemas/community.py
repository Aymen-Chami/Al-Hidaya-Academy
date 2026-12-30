from datetime import date
from typing import Annotated, Self

from pydantic import Field, StringConstraints, model_validator

from app.models.enums import EventKind, ItemKind, Period
from app.schemas.common import Schema

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Details = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class AbsenceIn(Schema):
    student_id: int
    day: date
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class AbsenceOut(AbsenceIn):
    id: int
    can_cancel: bool


class ComingAbsenceOut(Schema):
    id: int
    day: date
    note: str
    first_name: str
    last_name: str
    classes: str


class _Days(Schema):
    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.first_day and self.last_day and not 0 <= (self.last_day - self.first_day).days <= 400:  # type: ignore[attr-defined]
            raise ValueError("The last day must come after the first")
        return self


class SchoolDatesIn(_Days):
    first_day: date | None
    last_day: date | None


class EventIn(_Days):
    kind: EventKind
    title: Title
    first_day: date
    last_day: date
    details: Details = ""


class EventEditIn(EventIn):
    clear_marks: bool = False  # for a day without class: remove attendance already taken on it


class NewEventIn(EventEditIn):
    announce: bool = False  # also post it as an announcement, which emails families and staff


class EventOut(EventIn):
    id: int


class CalendarOut(SchoolDatesIn):
    events: list[EventOut]
    class_days: list[date]  # Sundays with class


class HomeworkOut(Schema):
    newsletter_id: int
    student_id: int
    class_name: str
    period: Period
    sunday: date
    homework: str
    done: bool


class HomeworkIn(Schema):
    done: bool


class ItemIn(Schema):
    id: int | None = None  # an existing line being kept
    kind: ItemKind
    name: Title
    spots: Annotated[int, Field(ge=1, le=100)]


class SheetIn(Schema):
    title: Title
    details: Details = ""
    day: date
    items: Annotated[list[ItemIn], Field(min_length=1, max_length=30)]


class NewSheetIn(SheetIn):
    announce: bool = False  # also email every family about it


class SignupIn(Schema):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""


class SignupOut(Schema):
    name: str  # first name and last initial; staff see the full name
    email: str | None  # staff only
    note: str
    mine: bool


class ItemOut(Schema):
    id: int
    kind: ItemKind
    name: str
    spots: int
    people: list[SignupOut]


class SheetOut(Schema):
    id: int
    title: str
    details: str
    day: date
    items: list[ItemOut]


class TimeEntryIn(Schema):
    day: date
    minutes: Annotated[int, Field(ge=1, le=1440)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class TimeEntryOut(TimeEntryIn):
    id: int


class PayIn(Schema):
    minutes: Annotated[int, Field(ge=0)]  # the hours the Principal was looking at
    amount_cents: Annotated[int, Field(ge=0, le=10_000_000)]
    paid_on: date | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] = ""


class PayOut(PayIn):
    pass


class TimesheetMonthOut(Schema):
    month: date
    minutes: int
    entries: list[TimeEntryOut]
    pay: PayOut | None


class MyTimesheetOut(Schema):
    enabled: bool
    months: list[TimesheetMonthOut]


class TimesheetAccessIn(Schema):
    enabled: bool


class TeacherTimesheetOut(TimesheetMonthOut):
    teacher_id: int
    name: str
    enabled: bool


class FollowUpSettings(Schema):
    absences_in_row: Annotated[int, Field(ge=2, le=10)] = 3
    low_rate_percent: Annotated[int, Field(ge=1, le=99)] = 70


class ChildRef(Schema):
    student_id: int
    first_name: str
    last_name: str
    parent: str | None
    phone: str | None
    email: str | None


class FollowUpOut(ChildRef):
    absences_in_row: int
    rate: int | None  # this quarter, once there are enough days to say


class LatestDayOut(Schema):
    day: date
    came: int
    expected: int
    usual: int | None  # how many came on average over the days before


class QuarterTuitionOut(Schema):
    label: str
    billed_cents: int
    paid_cents: int
    owed_cents: int  # everything due by now, from any quarter
    late_cents: int  # the part more than 30 days late
    late_families: list[str]


class SeatsOut(Schema):
    id: int
    name: str
    period: Period
    teacher: str | None
    students: int
    capacity: int
    waitlist: int


class LateOut(Schema):
    id: int
    name: str
    period: Period
    teacher: str | None
    tardy: int
    marks: int


class TeacherWorkOut(Schema):
    id: int
    name: str
    attendance_done: int
    attendance_due: int
    newsletters_done: int
    newsletters_due: int
    typical_hours: float | None
    waiting: int


class MonthChangeOut(Schema):
    month: date
    joined: int
    left: int
    total: int
    last_year: int | None


class ReportsOut(Schema):
    seats: list[SeatsOut]
    late: list[LateOut]
    enrollment: list[MonthChangeOut]
    teachers: list[TeacherWorkOut] | None  # the Principal only
