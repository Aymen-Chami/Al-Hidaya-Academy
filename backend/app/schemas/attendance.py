from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from app.models.enums import AttendanceStatus, EnrollmentStatus, Period
from app.schemas.common import Schema, TeacherRef


class AttendanceClassOut(Schema):
    id: int
    name: str
    period: Period
    teacher: TeacherRef | None
    student_count: int
    marked_count: int  # students with a mark on the requested day


class FoundStudentOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    class_ids: list[int]


class AttendanceStudentOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    enrollment_status: EnrollmentStatus


class AttendanceMarkOut(Schema):
    student_id: int
    day: date
    status: AttendanceStatus
    note: str | None


class EarlierMarkOut(Schema):
    student_id: int
    day: date
    status: AttendanceStatus
    class_name: str


class AttendanceSheetOut(Schema):
    id: int
    name: str
    period: Period
    students: list[AttendanceStudentOut]
    records: list[AttendanceMarkOut]
    earlier: list[EarlierMarkOut]  # from the class a student was in before this one


class AttendanceMarkIn(Schema):
    student_id: int
    status: AttendanceStatus | None  # null clears the mark
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None  # "Other" only

    @model_validator(mode="after")
    def _note_belongs_to_other(self) -> Self:
        if self.note and self.status != AttendanceStatus.OTHER:
            raise ValueError("Only Other can have a note")
        return self


class AttendanceSaveIn(Schema):
    marks: Annotated[list[AttendanceMarkIn], Field(min_length=1, max_length=500)]


class ChildAttendanceEntry(Schema):
    day: date
    class_name: str
    period: Period
    status: AttendanceStatus


class ChildAttendanceOut(Schema):
    student_id: int
    records: list[ChildAttendanceEntry]


class YearResetIn(Schema):
    confirm: Literal[True]


class YearArchiveOut(Schema):
    id: int
    filename: str
    student_count: int
    enrollment_count: int
    has_excel: bool
    created_at: datetime
