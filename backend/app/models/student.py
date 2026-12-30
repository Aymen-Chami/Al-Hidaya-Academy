from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, Identity, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Student(Base):
    """A child. Belongs to a family account; walk-ins created by staff may have no family."""

    __tablename__ = "students"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    family_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    # A parent asked to remove this child; the Principal decides, because school records go with them.
    removal_requested_at: Mapped[datetime | None]
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class StudentSafety(Base):
    """What a teacher needs in an emergency. Written by the parent (or staff), read by the parent,
    staff, and the teachers of the child's classes."""

    __tablename__ = "student_safety"

    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"), primary_key=True)
    allergies: Mapped[str] = mapped_column(Text)
    contact1_name: Mapped[str] = mapped_column(String(120))
    contact1_phone: Mapped[str] = mapped_column(String(40))
    contact2_name: Mapped[str] = mapped_column(String(120))
    contact2_phone: Mapped[str] = mapped_column(String(40))
    pickup: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())
