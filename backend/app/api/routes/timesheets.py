"""Hours and pay, between the Principal and one teacher. Management and other teachers have no access."""

from datetime import date

from fastapi import APIRouter, status

from app.api.deps import PrincipalUser, SessionDep, TeacherUser, actor
from app.core import clock
from app.schemas.communication import CreatedOut
from app.schemas.community import MyTimesheetOut, PayIn, TeacherTimesheetOut, TimeEntryIn, TimesheetAccessIn
from app.services.engine import timesheets as engine
from app.services.engine.tx import engine_tx
from app.services.queries import timesheets

router = APIRouter(tags=["timesheets"])


@router.get("/me/timesheet")
async def my_timesheet(user: TeacherUser, session: SessionDep) -> MyTimesheetOut:
    return MyTimesheetOut.model_validate(await timesheets.mine(session, user.id))


@router.post("/me/timesheet", status_code=status.HTTP_201_CREATED)
async def add_hours(body: TimeEntryIn, user: TeacherUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.save_entry(tx, actor(user), None, body.model_dump()))


@router.put("/me/timesheet/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def change_hours(entry_id: int, body: TimeEntryIn, user: TeacherUser) -> None:
    async with engine_tx() as tx:
        await engine.save_entry(tx, actor(user), entry_id, body.model_dump())


@router.delete("/me/timesheet/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_hours(entry_id: int, user: TeacherUser) -> None:
    async with engine_tx() as tx:
        await engine.remove_entry(tx, actor(user), entry_id)


@router.get("/timesheets")
async def list_timesheets(
    user: PrincipalUser, session: SessionDep, month: date | None = None
) -> list[TeacherTimesheetOut]:
    """Every teacher for the month containing this day (default: this month)."""
    rows = await timesheets.for_principal(session, month or clock.school_today())
    return [TeacherTimesheetOut.model_validate(r) for r in rows]


@router.put("/timesheets/{teacher_id}/access", status_code=status.HTTP_204_NO_CONTENT)
async def set_timesheet_access(teacher_id: int, body: TimesheetAccessIn, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await engine.set_access(tx, actor(user), teacher_id, body.enabled)


@router.put("/timesheets/{teacher_id}/{month}", status_code=status.HTTP_204_NO_CONTENT)
async def set_pay(teacher_id: int, month: date, body: PayIn, user: PrincipalUser) -> None:
    """Enters the payment for a month and closes its hours. The teacher is told by email, without the amount."""
    async with engine_tx() as tx:
        await engine.set_pay(tx, actor(user), teacher_id, month, body.model_dump())


@router.delete("/timesheets/{teacher_id}/{month}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_pay(teacher_id: int, month: date, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await engine.remove_pay(tx, actor(user), teacher_id, month)
