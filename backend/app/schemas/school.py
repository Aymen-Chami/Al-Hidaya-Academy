"""Safety information, removal requests, announcements, and the Excel import."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.models.enums import AttendanceStatus, Audience, Period
from app.schemas.common import Name, Schema
from app.schemas.community import ChildRef, FollowedUpOut, FollowUpOut, LatestDayOut, QuarterTuitionOut

Text120 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Text40 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
Text1000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Required120 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Required40 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=40)]


class SafetyIn(Schema):
    allergies: Text1000 = ""
    contact1_name: Required120
    contact1_phone: Required40
    contact2_name: Text120 = ""
    contact2_phone: Text40 = ""
    pickup: Text1000 = ""


class SafetyOut(Schema):
    allergies: str
    contact1_name: str
    contact1_phone: str
    contact2_name: str
    contact2_phone: str
    pickup: str
    updated_at: datetime


class ParentOut(Schema):
    name: str
    phone: str | None


class ClassSafetyOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    parent: ParentOut | None
    safety: SafetyOut | None


class RemovalRequestOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    family_name: str
    family_email: str
    requested_at: datetime


class RemovalDecisionIn(Schema):
    approve: bool


class LinkIn(Schema):
    family_id: int


class UnlinkedOut(Schema):
    student_id: int
    first_name: str
    last_name: str
    classes: str
    # Families who already added a child with exactly this name.
    suggestions: list["FamilyRef"]


class FamilyRef(Schema):
    id: int
    name: str
    email: str


class AnnouncementEditIn(Schema):
    title: Required120
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class AnnouncementIn(AnnouncementEditIn):
    """For an audience, or for the families of one class."""

    audience: Audience | None = None
    class_id: int | None = None

    @model_validator(mode="after")
    def one_target(self) -> "AnnouncementIn":
        if (self.audience is None) == (self.class_id is None):
            raise ValueError("Choose an audience or a class")
        return self


class AnnouncementOut(Schema):
    id: int
    title: str
    body: str
    audience: Audience
    class_name: str | None
    sender: str | None  # the teacher or staff member, for class announcements
    can_edit: bool
    created_at: datetime
    updated_at: datetime | None


class AudienceClassOut(Schema):
    id: int
    name: str
    period: Period
    families: int


class AudienceCountsOut(Schema):
    """How many people each choice emails. Teachers get only their classes."""

    families: int | None = None
    staff: int | None = None
    everyone: int | None = None
    classes: list[AudienceClassOut]


Lines = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class SchoolInfoIn(Schema):
    """Shown to every visitor on the front page."""

    class_times: Lines = ""
    address: Lines = ""
    contact: Lines = ""


class SchoolInfoOut(SchoolInfoIn):
    pass


class DayAttendanceOut(Schema):
    day: date
    on_time: int
    tardy: int
    absent: int


class ClassSizeOut(Schema):
    id: int
    name: str
    period: Period
    teacher: str | None
    students: int
    capacity: int


class MonthTuitionOut(Schema):
    month: date
    billed_cents: int
    paid_cents: int


class InsightsOut(Schema):
    attendance: list[DayAttendanceOut]
    classes: list[ClassSizeOut]
    follow_up: list[FollowUpOut]
    followed_up: list[FollowedUpOut]
    latest_day: LatestDayOut | None
    missing_safety: list[ChildRef]
    # The Principal only:
    tuition: list[MonthTuitionOut] | None
    quarter_tuition: QuarterTuitionOut | None


class ImportStudent(Schema):
    first_name: Name
    last_name: Name
    marks: Annotated[dict[date, AttendanceStatus], Field(max_length=120)]


class PreviewStudent(ImportStudent):
    state: Literal["new", "known", "ambiguous"]


class ImportTable(Schema):
    sheet: Required120
    period: Period
    class_id: int | None  # null = create a class
    students: Annotated[list[ImportStudent], Field(min_length=1, max_length=300)]


class PreviewTable(ImportTable):
    students: list[PreviewStudent]


class ImportClass(Schema):
    id: int
    name: str
    period: Period
    teacher: str | None


class ListedStudent(Schema):
    number: int | None = None  # the child's number in the app, when the list came from it
    first_name: Name
    last_name: Name
    email: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254)] | None


class StudentGroup(Schema):
    """The children of one class in an uploaded student list. An empty class name means no class."""

    class_name: Text120
    period: Period | None
    class_id: int | None  # null = create the class, unless class_name is empty
    students: Annotated[list[ListedStudent], Field(min_length=1, max_length=1000)]


class PreviewListed(ListedStudent):
    state: Literal["new", "known", "ambiguous", "other_family"]
    links: bool  # will be connected to the parent account with this email


class PreviewGroup(StudentGroup):
    students: list[PreviewListed]


class StudentImportIn(Schema):
    groups: Annotated[list[StudentGroup], Field(min_length=1, max_length=200)]


class StudentImportOut(Schema):
    classes_created: int
    students_created: int
    enrolled: int
    linked: int
    skipped: list[str]


class ImportPreviewOut(Schema):
    tables: list[PreviewTable]
    groups: list[PreviewGroup]  # from a student list; empty when the file has none
    without_class: int
    classes: list[ImportClass]
    hidden_rows: int
    unknown_marks: dict[str, int]
    similar_names: list[tuple[str, str]]


class ImportIn(Schema):
    tables: Annotated[list[ImportTable], Field(min_length=1, max_length=100)]


class ImportResultOut(Schema):
    classes_created: int
    students_created: int
    enrolled: int
    marks_added: int
    skipped: list[str]
