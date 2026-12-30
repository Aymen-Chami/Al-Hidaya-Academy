"""Absences parents report, the school calendar, homework, and event sign-up sheets."""

from fastapi import APIRouter, Response, status
from sqlalchemy import delete, insert, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import AdminUser, CanTeachUser, CurrentUser, SessionDep, actor
from app.core import clock
from app.core.errors import not_found
from app.models import homework_done_t, school_events_t, school_info_t
from app.models.enums import ADMIN_ROLES, Audience, EventKind
from app.schemas.communication import CreatedOut
from app.schemas.community import (
    AbsenceIn,
    AbsenceOut,
    CalendarOut,
    ComingAbsenceOut,
    EventEditIn,
    HomeworkIn,
    HomeworkOut,
    NewEventIn,
    NewSheetIn,
    SchoolDatesIn,
    SheetIn,
    SheetOut,
    SignupIn,
)
from app.services.calendar_ics import render_ics
from app.services.engine import absences, announcements, events
from app.services.engine.attendance import close_days
from app.services.engine.tx import engine_tx
from app.services.queries import community

router = APIRouter(tags=["community"])

# ---------------------------------------------------------------- absences


@router.get("/me/absences")
async def list_my_absences(user: CurrentUser, session: SessionDep) -> list[AbsenceOut]:
    return [AbsenceOut.model_validate(a) for a in await community.my_absences(session, user.id)]


@router.post("/me/absences", status_code=status.HTTP_204_NO_CONTENT)
async def report_absence(body: AbsenceIn, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await absences.report(tx, actor(user), body.student_id, body.day, body.note)


@router.delete("/me/absences/{report_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_absence(report_id: int, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await absences.cancel(tx, actor(user), report_id)


@router.get("/absences")
async def list_coming_absences(user: CanTeachUser, session: SessionDep) -> list[ComingAbsenceOut]:
    teacher_id = None if user.role in ADMIN_ROLES else user.id
    rows = await community.coming_absences(session, teacher_id=teacher_id)
    return [ComingAbsenceOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------- calendar (anyone can read it)


@router.get("/calendar")
async def get_calendar(session: SessionDep) -> CalendarOut:
    cal = await community.calendar(session)
    return CalendarOut.model_validate({**cal, "class_days": community.class_sundays(cal)})


@router.get("/calendar.ics")
async def get_calendar_file(session: SessionDep) -> Response:
    """The same dates for a phone or computer calendar, which can also subscribe to this address."""
    cal = await community.calendar(session)
    entries = [
        {"uid": f"class-{d}", "title": "Sunday School", "first_day": d, "last_day": d, "details": ""}
        for d in community.class_sundays(cal)
    ] + [{**e, "uid": f"event-{e['id']}"} for e in cal["events"]]
    return Response(
        render_ics(entries, clock.utcnow()),
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="al-hidayah-calendar.ics"'},
    )


@router.put("/calendar/dates", status_code=status.HTTP_204_NO_CONTENT)
async def save_school_dates(body: SchoolDatesIn, user: AdminUser) -> None:
    async with engine_tx() as tx:
        values = body.model_dump()
        stmt = pg_insert(school_info_t).values(id=1, class_times="", address="", contact="", **values)
        await tx.session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=values))
        tx.audit(actor(user), "calendar.dates_saved", "calendar", None, **{k: str(v) for k, v in values.items()})


@router.post("/calendar/events", status_code=status.HTTP_201_CREATED)
async def add_event(body: NewEventIn, user: AdminUser) -> CreatedOut:
    async with engine_tx() as tx:
        values = body.model_dump(exclude={"announce", "clear_marks"})
        if body.kind == EventKind.NO_CLASS:
            await close_days(tx, actor(user), body.first_day, body.last_day, clear_marks=body.clear_marks)
        stmt = insert(school_events_t).values(**values, updated_at=clock.utcnow())
        event_id = (await tx.session.execute(stmt.returning(school_events_t.c.id))).scalar_one()
        tx.audit(actor(user), "calendar.event_added", "event", event_id, title=body.title)
        if body.announce:
            text = community.event_announcement(values, await community.calendar(tx.session))
            await announcements.post(tx, actor(user), **text, audience=Audience.EVERYONE, class_id=None)
    return CreatedOut(id=event_id)


@router.put("/calendar/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def edit_event(event_id: int, body: EventEditIn, user: AdminUser) -> None:
    async with engine_tx() as tx:
        if body.kind == EventKind.NO_CLASS:
            await close_days(tx, actor(user), body.first_day, body.last_day, clear_marks=body.clear_marks)
        fields = body.model_dump(exclude={"clear_marks"})
        stmt = update(school_events_t).where(school_events_t.c.id == event_id)
        if not (await tx.session.execute(stmt.values(**fields, updated_at=clock.utcnow()))).rowcount:
            raise not_found("Event")
        tx.audit(actor(user), "calendar.event_edited", "event", event_id, title=body.title)


@router.delete("/calendar/events/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_event(event_id: int, user: AdminUser) -> None:
    async with engine_tx() as tx:
        if not (await tx.session.execute(delete(school_events_t).where(school_events_t.c.id == event_id))).rowcount:
            raise not_found("Event")
        tx.audit(actor(user), "calendar.event_removed", "event", event_id)


# ---------------------------------------------------------------- homework


@router.get("/me/homework")
async def my_homework(user: CurrentUser, session: SessionDep) -> list[HomeworkOut]:
    return [HomeworkOut.model_validate(h) for h in await community.homework(session, user.id)]


@router.put("/me/homework/{newsletter_id}/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def tick_homework(newsletter_id: int, student_id: int, body: HomeworkIn, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        mine = await community.homework(tx.session, user.id)
        if not any((h["newsletter_id"], h["student_id"]) == (newsletter_id, student_id) for h in mine):
            raise not_found("Homework")
        done = homework_done_t
        if body.done:
            values = {"newsletter_id": newsletter_id, "student_id": student_id, "created_at": clock.utcnow()}
            await tx.session.execute(pg_insert(done).values(**values).on_conflict_do_nothing())
        else:
            await tx.session.execute(
                delete(done).where(done.c.newsletter_id == newsletter_id, done.c.student_id == student_id)
            )


# ---------------------------------------------------------------- event sign-up sheets


@router.get("/events")
async def list_event_sheets(user: CurrentUser, session: SessionDep) -> list[SheetOut]:
    rows = await community.event_sheets(session, user.id, is_staff=user.role in ADMIN_ROLES)
    return [SheetOut.model_validate(s) for s in rows]


@router.post("/events", status_code=status.HTTP_201_CREATED)
async def add_event_sheet(body: NewSheetIn, user: AdminUser) -> CreatedOut:
    """Opens the sheet to everyone and, if asked, announces it to every family by email."""
    async with engine_tx() as tx:
        return CreatedOut(id=await events.create(tx, actor(user), body.model_dump()))


@router.put("/events/{sheet_id}", status_code=status.HTTP_204_NO_CONTENT)
async def edit_event_sheet(sheet_id: int, body: SheetIn, user: AdminUser) -> None:
    async with engine_tx() as tx:
        await events.edit(tx, actor(user), sheet_id, body.model_dump())


@router.delete("/events/{sheet_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_event_sheet(sheet_id: int, user: AdminUser) -> None:
    async with engine_tx() as tx:
        await events.remove(tx, actor(user), sheet_id)


@router.put("/events/items/{item_id}/me", status_code=status.HTTP_204_NO_CONTENT)
async def sign_up_for_item(item_id: int, body: SignupIn, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await events.sign_up(tx, actor(user), item_id, body.note)


@router.delete("/events/items/{item_id}/me", status_code=status.HTTP_204_NO_CONTENT)
async def leave_item(item_id: int, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await events.step_back(tx, actor(user), item_id)
