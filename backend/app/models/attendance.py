from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Identity,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import AttendanceStatus, db_enum


class AttendanceRecord(Base):
    """One child's attendance in one class on one day. No row means "not marked"."""

    __tablename__ = "attendance_records"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="RESTRICT"))
    class_id: Mapped[int] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"))
    day: Mapped[date]
    status: Mapped[AttendanceStatus] = mapped_column(db_enum(AttendanceStatus, "attendance_status"))
    note: Mapped[str | None] = mapped_column(String(100))  # why "Other": sick, travel, snow… Staff only.
    marked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())

    __table_args__ = (
        UniqueConstraint("student_id", "class_id", "day"),
        CheckConstraint("note IS NULL OR status = 'other'", name="note_only_on_other"),
        Index("ix_attendance_records_class_day", "class_id", "day"),
    )


class YearArchive(Base):
    """The enrollment PDF and Excel file saved by a year-end reset, in the same transaction as the reset."""

    __tablename__ = "year_archives"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    filename: Mapped[str] = mapped_column(String(120))
    pdf: Mapped[bytes] = mapped_column(LargeBinary)
    xlsx: Mapped[bytes | None] = mapped_column(LargeBinary)  # null for years saved before there was one
    student_count: Mapped[int]
    enrollment_count: Mapped[int]
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
