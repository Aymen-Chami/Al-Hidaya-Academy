"""Messages, the weekly newsletter, and the school's answers used by the parents' assistant."""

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
from app.models.enums import Audience, ThreadKind, db_enum


class MessageThread(Base):
    __tablename__ = "message_threads"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    kind: Mapped[ThreadKind] = mapped_column(db_enum(ThreadKind, "thread_kind"))
    subject: Mapped[str] = mapped_column(String(120))
    starter_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    # Set for kind=teacher. School questions go to whoever is Principal.
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    last_message_at: Mapped[datetime] = mapped_column(server_default=func.now())


class ThreadMessage(Base):
    __tablename__ = "thread_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("message_threads.id", ondelete="CASCADE"))
    sender_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # True for the teacher (or the Principal on a school question): what response times measure.
    is_answer: Mapped[bool]
    # A "Thank you!" the teacher set aside, so nobody is waiting for an answer to it.
    settled: Mapped[bool] = mapped_column(server_default=text("false"))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (Index("ix_thread_messages_thread_id_id", "thread_id", "id"),)


class ThreadRead(Base):
    __tablename__ = "thread_reads"

    thread_id: Mapped[int] = mapped_column(ForeignKey("message_threads.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    last_message_id: Mapped[int] = mapped_column(BigInteger)


class Newsletter(Base):
    """What one class covered on one Sunday."""

    __tablename__ = "newsletters"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    sunday: Mapped[date]
    covered: Mapped[str] = mapped_column(Text)
    homework: Mapped[str | None] = mapped_column(Text)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (UniqueConstraint("class_id", "sunday"),)


class ReminderSent(Base):
    """Remembers one-off reminders so a restart never sends the same one twice."""

    __tablename__ = "reminders_sent"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SchoolAnswer(Base):
    """A question and answer the Principal has approved. The assistant answers from these."""

    __tablename__ = "school_answers"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    question: Mapped[str] = mapped_column(String(200))
    answer: Mapped[str] = mapped_column(Text)
    published: Mapped[bool] = mapped_column(server_default=text("true"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AssistantQuestion(Base):
    """What people asked the assistant and what it said, so the Principal can improve the answers."""

    __tablename__ = "assistant_questions"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    question: Mapped[str] = mapped_column(String(500))
    answer: Mapped[str] = mapped_column(Text)
    answered: Mapped[bool]
    used_ai: Mapped[bool]
    # Whether the chat had said that the Principal sees the name. Earlier questions stay without one.
    named: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now(), index=True)


class Announcement(Base):
    """A message from the school to many people at once, emailed when it's posted."""

    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    audience: Mapped[Audience] = mapped_column(db_enum(Audience, "announcement_audience"))
    # Set: only for the families of this class. Deleted with it, or it would read as school-wide.
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime | None]


class SchoolInfo(Base):
    """One row (id 1) with what visitors see on the front page. Empty parts aren't shown."""

    __tablename__ = "school_info"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    class_times: Mapped[str] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text)
    contact: Mapped[str] = mapped_column(Text)
    # The Sundays with class run between these; no dates = the calendar shows events only.
    first_day: Mapped[date | None]
    last_day: Mapped[date | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)
