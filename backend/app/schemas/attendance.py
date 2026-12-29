from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field

from app.models.enums import AttendanceStatus, EnrollmentStatus, Period
from app.schemas.common import Schema, TeacherRef


class AttendanceClassOut(Schema):
    id: int
    name: str
    period: Period
    teacher: TeacherRef | None
    student_count: int
    marked_count: int  # students with a mark on the requested day


class AttendanceStudentOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    enrollment_status: EnrollmentStatus


class AttendanceMarkOut(Schema):
    student_id: int
    day: date
    status: AttendanceStatus


class AttendanceSheetOut(Schema):
    id: int
    name: str
    period: Period
    students: list[AttendanceStudentOut]
    records: list[AttendanceMarkOut]


class AttendanceMarkIn(Schema):
    student_id: int
    status: AttendanceStatus | None  # null clears the mark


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
    created_at: datetime
