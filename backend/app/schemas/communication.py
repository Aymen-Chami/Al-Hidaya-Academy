from datetime import date, datetime
from typing import Annotated

from pydantic import StringConstraints

from app.models.enums import Period, Role, ThreadKind
from app.schemas.common import Schema, TeacherRef

Body = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Subject = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RecipientOut(Schema):
    id: int
    label: str
    classes: str


class ThreadIn(Schema):
    kind: ThreadKind
    teacher_id: int | None = None
    subject: Subject
    body: Body


class ReplyIn(Schema):
    body: Body


class CreatedOut(Schema):
    id: int


class StarterOut(Schema):
    name: str
    role: Role


class ThreadOut(Schema):
    id: int
    kind: ThreadKind
    subject: str
    starter: StarterOut
    to: str
    last_message_at: datetime
    waiting_since: datetime | None
    preview: str
    message_count: int
    unread: bool


class MessageOut(Schema):
    id: int
    sender: str
    mine: bool
    body: str
    created_at: datetime


class ThreadDetailOut(ThreadOut):
    can_reply: bool
    can_settle: bool  # someone is waiting for this person, who may say no answer is needed
    messages: list[MessageOut]


class OversightThreadOut(ThreadOut):
    typical_hours: float | None


class TeacherResponseOut(Schema):
    id: int
    label: str
    conversations: int
    answers: int
    typical_hours: float | None
    waiting: int
    longest_wait_hours: float | None


class OversightOut(Schema):
    teachers: list[TeacherResponseOut]
    threads: list[OversightThreadOut]


class NewsletterIn(Schema):
    covered: Body
    homework: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class HomeworkTicksOut(Schema):
    done: list[str]
    not_yet: list[str]


class NewsletterCopy(Schema):
    on: bool


class ClassNewsletterOut(Schema):
    id: int
    name: str
    period: Period
    teacher: TeacherRef | None
    covered: str | None
    homework: str | None
    ticks: HomeworkTicksOut | None  # once parents can see the homework
    updated_at: datetime | None
    missing: bool


class FamilyNewsletterOut(Schema):
    id: int
    sunday: date
    class_name: str
    period: Period
    teacher: str | None
    covered: str
    homework: str | None


class AnswerIn(Schema):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    answer: Body
    published: bool = True


class AnswerOut(AnswerIn):
    id: int


class AskIn(Schema):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


class GuideTopicOut(Schema):
    id: str
    section: str
    title: str
    words: str  # also found by these
    page: str  # the page it happens on
    steps: list[str]
    tip: str | None


class GuideStartOut(Schema):
    page: str
    text: str


class RoleGuideOut(Schema):
    role: Role
    start: list[GuideStartOut]
    topics: list[GuideTopicOut]


class GuideOut(Schema):
    guides: list[RoleGuideOut]  # the reader's own first


class AskOut(Schema):
    answer: str
    answered: bool
    used_ai: bool
    topic: GuideTopicOut | None  # when the answer is from the guide
    more: list[GuideTopicOut]  # others that may help


class RemovedOut(Schema):
    removed: int


class AskerOut(Schema):
    name: str
    role: Role


class AskedOut(Schema):
    id: int
    by: AskerOut | None  # None for questions from before people were told
    question: str
    answer: str
    answered: bool
    used_ai: bool
    created_at: datetime


class AssistantAdminOut(Schema):
    ai_connected: bool
    answers: list[AnswerOut]
    asked: list[AskedOut]


class AlertsOut(Schema):
    """Counts for the badges in the menu."""

    messages: int
    payments: int
    newsletters: int
    overdue: int  # families behind on tuition (Principal only)
    payment_notices: int  # payments parents say they sent, waiting for the Principal
    timesheets: int  # months of teachers' hours without a payment yet (Principal only)
    has_timesheet: bool  # this teacher has a page for their hours
    removals: int  # children the Principal is asked to remove
