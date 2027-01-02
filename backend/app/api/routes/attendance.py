"""Attendance: staff see and edit every class, teachers only the classes they teach, families read
their own children's."""

import asyncio
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CanTeachUser, CurrentUser, SessionDep, actor
from app.core.errors import DomainError, not_found
from app.models import User
from app.models.enums import ADMIN_ROLES
from app.schemas.attendance import (
    AttendanceClassOut,
    AttendanceSaveIn,
    AttendanceSheetOut,
    ChildAttendanceOut,
    FoundStudentOut,
)
from app.services.attendance_pdf import render_attendance_pdf
from app.services.engine.attendance import save_marks
from app.services.engine.tx import engine_tx
from app.services.queries import attendance

router = APIRouter(tags=["attendance"])


def _scope(user: User) -> int | None:
    """None = every class; otherwise only classes taught by this id."""
    return None if user.role in ADMIN_ROLES else user.id


@router.get("/attendance/classes")
async def list_attendance_classes(
    user: CanTeachUser, session: SessionDep, day: date | None = None
) -> list[AttendanceClassOut]:
    """The classes this person can take attendance for, with how many students are marked on `day`."""
    rows = await attendance.attendance_classes(session, teacher_id=_scope(user), day=day)
    return [AttendanceClassOut.model_validate(r) for r in rows]


@router.get("/attendance/students")
async def list_attendance_students(user: CanTeachUser, session: SessionDep) -> list[FoundStudentOut]:
    """The students in those classes, to find one by name."""
    rows = await attendance.attendance_students(session, teacher_id=_scope(user))
    return [FoundStudentOut.model_validate(r) for r in rows]


@router.get("/attendance/classes/{class_id}")
async def get_attendance_sheet(class_id: int, user: CanTeachUser, session: SessionDep) -> AttendanceSheetOut:
    sheet = await attendance.attendance_sheet(session, class_id, teacher_id=_scope(user))
    if sheet is None:
        raise not_found("Class")
    return AttendanceSheetOut.model_validate(sheet)


@router.put("/attendance/classes/{class_id}/days/{day}", status_code=status.HTTP_204_NO_CONTENT)
async def save_attendance(class_id: int, day: date, body: AttendanceSaveIn, user: CanTeachUser) -> None:
    """Sets the given students' marks for one day; a null status clears the mark."""
    async with engine_tx() as tx:
        marks = {m.student_id: m.status for m in body.marks}
        notes = {m.student_id: m.note for m in body.marks if m.note}
        await save_marks(tx, actor(user), class_id, day, marks, notes)


@router.get("/attendance/report.pdf")
async def attendance_report_pdf(
    user: CanTeachUser,
    session: SessionDep,
    start: date,
    end: date,
    quarter: Annotated[int | None, Query(ge=1, le=4)] = None,
    class_id: int | None = None,
) -> Response:
    """Attendance between two dates, for one class or every class this person can see. `quarter` only
    sets the title: the dates decide what is included."""
    if not timedelta(0) <= end - start <= timedelta(days=366):
        raise DomainError(
            "INVALID_RANGE", "The end date must be after the start date, within one year.", status_code=422
        )
    teacher_id = _scope(user)
    if class_id is not None and await attendance.attendance_sheet(session, class_id, teacher_id=teacher_id) is None:
        raise not_found("Class")
    classes = await attendance.attendance_report(
        session, start=start, end=end, teacher_id=teacher_id, class_id=class_id
    )
    await session.commit()  # done reading: don't hold the connection while drawing
    # Drawing every class takes a moment; keep it off the event loop so other requests aren't blocked.
    pdf = await asyncio.to_thread(render_attendance_pdf, classes, start=start, end=end, quarter=quarter)
    label = f"q{quarter}-" if quarter else ""
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="attendance-{label}{start}-to-{end}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/me/attendance")
async def my_children_attendance(user: CurrentUser, session: SessionDep) -> list[ChildAttendanceOut]:
    return [ChildAttendanceOut.model_validate(c) for c in await attendance.family_attendance(session, user.id)]
