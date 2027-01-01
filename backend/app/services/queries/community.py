"""Reads for absences, the calendar, homework and event sign-ups."""

from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.school_year import school_year_of
from app.models import (
    absence_reports_t,
    archives_t,
    classes_t,
    enrollments_t,
    event_sheets_t,
    homework_done_t,
    newsletters_t,
    school_events_t,
    school_info_t,
    sheet_items_t,
    sheet_signups_t,
    students_t,
    users_t,
)
from app.models.enums import ACTIVE_STATUSES, EnrollmentStatus, EventKind

HOMEWORK_DAYS = 13  # last Sunday's homework, and the one before until the next is written


async def my_absences(session: AsyncSession, family_id: int) -> list[dict]:
    """Today's and coming absences this family reported."""
    r = absence_reports_t
    stmt = (
        select(r.c.id, r.c.student_id, r.c.day, r.c.note, r.c.applied_at.is_(None).label("can_cancel"))
        .join(students_t, students_t.c.id == r.c.student_id)
        .where(students_t.c.family_id == family_id, r.c.day >= clock.school_today())
        .order_by(r.c.day, r.c.id)
    )
    return [dict(x) for x in (await session.execute(stmt)).mappings()]


async def coming_absences(session: AsyncSession, *, teacher_id: int | None) -> list[dict]:
    """Reported absences from today on, for a teacher's classes (staff: every class)."""
    r = absence_reports_t
    stmt = (
        select(
            r.c.id,
            r.c.day,
            r.c.note,
            students_t.c.first_name,
            students_t.c.last_name,
            func.string_agg(classes_t.c.name, ", ").label("classes"),
        )
        .join(students_t, students_t.c.id == r.c.student_id)
        .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
        .join(classes_t, classes_t.c.id == enrollments_t.c.class_id)
        .where(
            r.c.day >= clock.school_today(),
            enrollments_t.c.status.in_(ACTIVE_STATUSES),
            ~covers_day_off(r.c.day),
        )
        .group_by(r.c.id, students_t.c.id)
        .order_by(r.c.day, students_t.c.last_name, students_t.c.first_name)
    )
    if teacher_id is not None:
        stmt = stmt.where(classes_t.c.teacher_id == teacher_id)
    return [dict(x) for x in (await session.execute(stmt)).mappings()]


async def calendar(session: AsyncSession) -> dict:
    info = (await session.execute(select(school_info_t.c.first_day, school_info_t.c.last_day))).first()
    start = school_year_of(clock.school_today()).start
    stmt = select(school_events_t).where(school_events_t.c.last_day >= start)
    events = await session.execute(stmt.order_by(school_events_t.c.first_day, school_events_t.c.id))
    return {
        "first_day": info.first_day if info else None,
        "last_day": info.last_day if info else None,
        "events": [dict(e) for e in events.mappings()],
    }


def covers_day_off(day):
    """A condition: `day` (a date, or a column to match against) is marked "No class" in the calendar."""
    e = school_events_t.c
    off = select(e.id).where(e.kind == EventKind.NO_CLASS, e.first_day <= day, e.last_day >= day)
    return off.exists()


async def day_off(session: AsyncSession, day: date) -> str | None:
    """What the calendar calls this day when there's no class, such as "Winter break"."""
    e = school_events_t.c
    stmt = select(e.title).where(e.kind == EventKind.NO_CLASS, e.first_day <= day, e.last_day >= day)
    return (await session.execute(stmt.order_by(e.id).limit(1))).scalar_one_or_none()


def class_sundays(cal: dict) -> list[date]:
    """Sundays between the first and last day of school, without the ones marked "no class"."""
    if not cal["first_day"] or not cal["last_day"]:
        return []
    off = [(e["first_day"], e["last_day"]) for e in cal["events"] if e["kind"] == EventKind.NO_CLASS]
    day = cal["first_day"] + timedelta(days=(6 - cal["first_day"].weekday()) % 7)
    out = []
    while day <= cal["last_day"]:
        if not any(a <= day <= b for a, b in off):
            out.append(day)
        day += timedelta(days=7)
    return out


def _long(day: date) -> str:
    return f"{day:%A, %B} {day.day}, {day.year}"


def event_announcement(event: dict, cal: dict) -> dict[str, str]:
    """The announcement for a new calendar date. `cal` already has it, so the next class day is right."""
    label = {EventKind.NO_CLASS: "No class: ", EventKind.EXAM: "Exam: ", EventKind.EVENT: ""}[event["kind"]]
    first, last = event["first_day"], event["last_day"]
    when = f"on {_long(first)}" if first == last else f"from {_long(first)} to {_long(last)}"
    if event["kind"] == EventKind.NO_CLASS:
        lines = [f"There is no class {when}."]
        if back := next((d for d in class_sundays(cal) if d > last), None):
            lines.append(f"The next class is on {_long(back)}.")
    else:
        lines = [f"This is {when}."]
    body = " ".join(lines) + (f"\n\n{event['details']}" if event["details"] else "")
    return {"title": f"{label}{event['title']}"[:120], "body": body}


PUBLISH_HOUR = 9


def published_at(sunday: date) -> datetime:
    return datetime.combine(sunday + timedelta(days=2), time(PUBLISH_HOUR), clock.school_now().tzinfo)


def newest_published() -> date:
    """The latest Sunday whose newsletters (and homework) parents can see: from Tuesday at 9 am."""
    now = clock.school_now()
    sunday = now.date() - timedelta(days=(now.weekday() + 1) % 7)
    since = (now.date() - sunday).days
    return sunday if since > 2 or (since == 2 and now.hour >= PUBLISH_HOUR) else sunday - timedelta(days=7)


async def homework(session: AsyncSession, family_id: int) -> list[dict]:
    """The latest homework in each class this family's children are approved in, per child."""
    last_reset = (await session.execute(select(func.max(archives_t.c.created_at)))).scalar_one()
    this_year = [newsletters_t.c.created_at > last_reset] if last_reset else []
    newest = (
        select(newsletters_t.c.class_id, func.max(newsletters_t.c.sunday).label("sunday"))
        .where(
            newsletters_t.c.sunday >= clock.school_today() - timedelta(days=HOMEWORK_DAYS),
            newsletters_t.c.sunday <= newest_published(),
            *this_year,
        )
        .group_by(newsletters_t.c.class_id)
        .subquery("newest")
    )
    n, done = newsletters_t, homework_done_t
    stmt = (
        select(
            n.c.id.label("newsletter_id"),
            n.c.sunday,
            n.c.homework,
            students_t.c.id.label("student_id"),
            classes_t.c.name.label("class_name"),
            classes_t.c.period,
            done.c.student_id.is_not(None).label("done"),
        )
        .join(newest, and_(newest.c.class_id == n.c.class_id, newest.c.sunday == n.c.sunday))
        .join(classes_t, classes_t.c.id == n.c.class_id)
        .join(enrollments_t, enrollments_t.c.class_id == n.c.class_id)
        .join(students_t, students_t.c.id == enrollments_t.c.student_id)
        .outerjoin(done, and_(done.c.newsletter_id == n.c.id, done.c.student_id == students_t.c.id))
        .where(
            students_t.c.family_id == family_id,
            enrollments_t.c.status == EnrollmentStatus.APPROVED,
            n.c.homework.is_not(None),
        )
        .order_by(students_t.c.id, classes_t.c.period)
    )
    return [dict(x) for x in (await session.execute(stmt)).mappings()]


async def event_sheets(session: AsyncSession, user_id: int, *, is_staff: bool) -> list[dict]:
    """Coming events with every line and who took it. Parents see first names and last initials, so
    two families don't bring the same thing; staff see full names and emails."""
    stmt = select(event_sheets_t).where(event_sheets_t.c.day >= clock.school_today())
    sheets = [
        {**s, "items": []}
        for s in (await session.execute(stmt.order_by(event_sheets_t.c.day, event_sheets_t.c.id))).mappings()
    ]
    by_sheet = {s["id"]: s for s in sheets}
    items: dict[int, dict] = {}
    stmt = select(sheet_items_t).where(sheet_items_t.c.sheet_id.in_(by_sheet)).order_by(sheet_items_t.c.position)
    for i in (await session.execute(stmt)).mappings():
        items[i["id"]] = {**i, "people": []}
        by_sheet[i["sheet_id"]]["items"].append(items[i["id"]])
    u, s = users_t, sheet_signups_t
    stmt = (
        select(s.c.item_id, s.c.user_id, s.c.note, u.c.first_name, u.c.last_name, u.c.email)
        .join(u, u.c.id == s.c.user_id)
        .where(s.c.item_id.in_(items))
        .order_by(s.c.created_at, s.c.user_id)
    )
    for r in await session.execute(stmt):
        items[r.item_id]["people"].append(
            {
                "name": f"{r.first_name} {r.last_name}" if is_staff else f"{r.first_name} {r.last_name[:1]}.",
                "email": r.email if is_staff else None,
                "note": r.note,
                "mine": r.user_id == user_id,
            }
        )
    return sheets
