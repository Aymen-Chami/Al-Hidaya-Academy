"""Attendance: staff see and edit every class, teachers only the classes they teach, families read
their own children's."""

from datetime import date

from fastapi import APIRouter, status

from app.api.deps import CanTeachUser, CurrentUser, SessionDep, actor
from app.core.errors import not_found
from app.models import User
from app.models.enums import ADMIN_ROLES
from app.schemas.attendance import AttendanceClassOut, AttendanceSaveIn, AttendanceSheetOut, ChildAttendanceOut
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
        await save_marks(tx, actor(user), class_id, day, {m.student_id: m.status for m in body.marks})


@router.get("/me/attendance")
async def my_children_attendance(user: CurrentUser, session: SessionDep) -> list[ChildAttendanceOut]:
    return [ChildAttendanceOut.model_validate(c) for c in await attendance.family_attendance(session, user.id)]
