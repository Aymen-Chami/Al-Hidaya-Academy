from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints

from app.models.enums import GROWTH, Period, StarReason
from app.schemas.common import Name, Schema

Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Level = Annotated[int, Field(ge=1, le=4)]  # Starting, Developing, On track, Mastered


class SkillOut(Schema):
    id: int
    name: str


class SkillLevelOut(Schema):
    skill_id: int
    level: int


class StudentProgressOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    stars: int
    stars_week: int  # from this class, since the latest Sunday
    points_left: int
    levels: list[SkillLevelOut]


class ClassProgressOut(Schema):
    id: int
    name: str
    period: Period
    skills: list[SkillOut]
    students: list[StudentProgressOut]


class SkillIn(Schema):
    name: Name


class LevelIn(Schema):
    student_id: int
    level: Level
    note: Note | None = None


class CommentIn(Schema):
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def _a_value(reason: StarReason) -> StarReason:
    if reason not in GROWTH:
        raise ValueError("Choose one of the school's values.")
    return reason


GrowthValue = Annotated[StarReason, AfterValidator(_a_value)]


class StarsIn(Schema):
    stars: Annotated[int, Field(ge=1, le=5)]
    reason: GrowthValue


class ClassStarsIn(StarsIn):
    student_ids: Annotated[list[int], Field(min_length=1, max_length=100)]


class GivenOut(Schema):
    ids: list[int]  # one per child, to take them back


class RedeemIn(Schema):
    points: Annotated[int, Field(ge=1, le=1000)]
    prize: Name


UndoKind = Literal["comments", "stars", "redemptions"]


class _Entry(Schema):
    id: int
    created_at: datetime
    class_id: int | None
    class_name: str | None
    teacher: str | None
    can_undo: bool


class StarOut(_Entry):
    stars: int
    reason: StarReason


class RedemptionOut(_Entry):
    points: int
    prize: str


class CommentOut(_Entry):
    body: str


class LevelHistoryOut(Schema):
    level: int
    note: str | None
    created_at: datetime


class SkillHistoryOut(Schema):
    name: str
    class_name: str
    history: list[LevelHistoryOut]


class AttendanceTotalsOut(Schema):
    on_time: int
    tardy: int
    absent: int
    rate: int | None


class PointsOut(Schema):
    stars: int
    points_earned: int
    points_used: int
    points_left: int


class ReportStudentOut(Schema):
    id: int
    first_name: str
    last_name: str


class ClassSkillReportOut(Schema):
    name: str
    history: list[LevelHistoryOut]  # empty: no level was set in these dates


class ClassReportOut(Schema):
    id: int
    name: str
    period: Period
    teacher: str | None
    attendance: AttendanceTotalsOut
    stars: int
    skills: list[ClassSkillReportOut]
    comments: list[CommentOut]


class ValueStarsOut(Schema):
    value: StarReason
    home: int  # in the report's dates, seen by the parents; never in the others
    week: int  # since the latest Sunday
    stars: int  # in the report's dates
    year: int


class WeekStarsOut(Schema):
    sunday: date
    stars: int
    total: int  # all stars up to the end of that week, this school year


class StarSummaryOut(Schema):
    week: int
    year: int
    values: list[ValueStarsOut]  # always all six, in the order that spells GROWTH
    other: int  # in the report's dates, given before the values
    weeks: list[WeekStarsOut]  # this school year, from the first stars on


class StudentReportOut(Schema):
    student: ReportStudentOut
    start: date
    end: date
    attendance: AttendanceTotalsOut
    classes: list[ClassReportOut]
    growth: StarSummaryOut
    points: PointsOut
    stars_in_range: int
    stars: list[StarOut]
    redemptions: list[RedemptionOut]
    skills: list[SkillHistoryOut]
    comments: list[CommentOut]
