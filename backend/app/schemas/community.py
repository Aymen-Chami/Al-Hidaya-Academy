from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.models.enums import EventKind, ItemKind, Period, Role, StarReason
from app.schemas.common import Schema
from app.schemas.progress import GrowthValue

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


class FollowedUpOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    note: str | None
    by: str | None
    done_at: datetime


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


class PortalPersonOut(Schema):
    id: int
    first_name: str
    last_name: str
    role: Role
    last_at: datetime | None
    days: int  # of the last 30
    visits: int  # in them
    reminded: date | None  # the latest "we miss you" email


class PortalWeekOut(Schema):
    sunday: date
    role: Role
    people: int


class PortalSettingsIn(Schema):
    miss_you_days: Literal[7, 14] | None  # parents away this long get a friendly email; None = nobody


class PortalUseOut(Schema):
    since: date | None  # the first day counted
    miss_you_days: int | None
    people: list[PortalPersonOut]
    weeks: list[PortalWeekOut]


class ChecklistEntryOut(Schema):
    key: str  # attendance, stars, progress, newsletter, hours, or own: one the Principal added
    label: str
    done: bool


class ChecklistClassOut(Schema):
    id: int
    name: str
    period: Period
    items: list[ChecklistEntryOut]


class ChecklistGeneralOut(ChecklistEntryOut):
    id: int | None  # set for the ones teachers tick themselves


class MyChecklistOut(Schema):
    day: date
    off: str | None
    classes: list[ChecklistClassOut]
    general: list[ChecklistGeneralOut]


class ChecklistItemIn(Schema):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class ChecklistItemOut(Schema):
    id: int
    name: str


class TickIn(Schema):
    day: date
    done: bool


class FollowUpDoneIn(Schema):
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class TeacherWorkOut(Schema):
    id: int
    name: str
    attendance_done: int  # all marked on the day itself
    attendance_due: int
    students: int
    starred: int  # of them, given stars in these days
    updated: int  # of them, with a new level or comment
    checklist_done: int  # hours and the Principal's own lines; the rest has its own share
    checklist_due: int
    score: int | None  # the average of the shares with something due, out of 100
    left: list[str]  # open on the checklist of the last school day
    newsletters_done: int  # before families got it
    newsletters_due: int
    answers_done: int  # parents answered within two days
    answers_due: int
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


class _ClassRow(Schema):
    id: int
    name: str
    period: Period
    teacher: str | None


class ReportCardClassOut(_ClassRow):
    students: int
    skills: int  # 0: the teacher hasn't said what the class works on
    missing_levels: list[str]
    missing_comments: list[str]


class QuarterChoiceOut(Schema):
    number: int
    label: str


class ReportCardsOut(Schema):
    number: int
    label: str
    quarters: list[QuarterChoiceOut]
    classes: list[ReportCardClassOut]


class LearningOut(_ClassRow):
    skill_id: int
    skill: str
    counts: list[int]  # Starting, Developing, On track, Mastered
    unset: list[str]
    unchanged: list[str]  # at the same level for two months, and not mastered


class HomeworkReportOut(_ClassRow):
    weeks: int  # newsletters with homework in the last four weeks
    done: int  # ticks by parents
    total: int
    none: list[str]  # children without any


class _RateOut(Schema):
    rate: int | None
    last_rate: int | None
    days: int
    slipping: bool


class PeriodRateOut(_RateOut):
    period: Period


class ClassRateOut(_ClassRow, _RateOut):
    low: list[str]


class AttendanceReportOut(Schema):
    label: str
    last_label: str | None
    low_percent: int
    periods: list[PeriodRateOut]
    classes: list[ClassRateOut]


class MonthAheadOut(Schema):
    month: date
    monthly_cents: int
    quarterly_cents: int
    paid_cents: int


class TuitionAheadOut(Schema):
    months: list[MonthAheadOut]
    due_bills: int  # this school year, due before today
    paid_on_time: int
    discount_cents: int
    free_children: int


class TopicOut(Schema):
    topic: str
    count: int
    waiting: int


class FamiliesReportOut(Schema):
    parents: int
    not_signed_up: list[str]
    no_child: list[str]
    no_class: list[str]
    no_account: list[str]
    feedback: list[TopicOut] | None  # the Principal only


class AnalyticsOut(Schema):
    report_cards: ReportCardsOut
    learning: list[LearningOut]
    homework: list[HomeworkReportOut]
    attendance: AttendanceReportOut
    tuition: TuitionAheadOut | None  # the Principal only
    families: FamiliesReportOut


class ValueWeekIn(Schema):
    value: GrowthValue | None  # None: whose turn it is
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class ValueWeekOut(Schema):
    sunday: date
    value: StarReason
    chosen: bool
    note: str | None
    turn: int


class HomeStarIn(Schema):
    given: bool


class HomeStarOut(Schema):
    day: date
    value: StarReason


class WeekClassOut(Schema):
    id: int
    name: str
    covered: str | None


class ValueCountOut(Schema):
    value: StarReason
    stars: int


class WeekChildOut(Schema):
    student_id: int
    first_name: str
    classes: list[WeekClassOut]
    stars: list[ValueCountOut]  # from class, since that Sunday
    home: list[HomeStarOut]  # this calendar week


class WeekTeacherOut(Schema):
    id: int
    name: str
    thanked: bool


class StreakOut(Schema):
    weeks: int
    this_week: bool


class FamilyWeekOut(Schema):
    sunday: date
    today: date
    value: ValueWeekOut
    children: list[WeekChildOut]
    teachers: list[WeekTeacherOut]
    streak: StreakOut


class ThanksOut(Schema):
    name: str
    created_at: datetime
