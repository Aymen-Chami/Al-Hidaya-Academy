"""Teachers' hours and pay. Callers decide who may see them: that teacher, or the Principal."""

from datetime import date

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.school_year import month_of
from app.models import teacher_pay_t, time_entries_t, timesheet_access_t, users_t
from app.models.enums import Role

MONTHS_SHOWN = 12


async def _months(session: AsyncSession, *teacher_ids: int, only: date | None = None) -> dict[tuple[int, date], dict]:
    """(teacher, first of month) -> its hours and payment, for months that have either."""
    t, p = time_entries_t, teacher_pay_t
    entries = select(t).where(t.c.teacher_id.in_(teacher_ids)).order_by(t.c.day, t.c.id)
    pay = select(p).where(p.c.teacher_id.in_(teacher_ids))
    if only:
        span = month_of(only)
        entries, pay = entries.where(t.c.day.between(span.start, span.end)), pay.where(p.c.month == span.start)
    out: dict[tuple[int, date], dict] = {}

    def month(teacher_id: int, first: date) -> dict:
        empty = {"month": first, "minutes": 0, "entries": [], "pay": None}
        return out.setdefault((teacher_id, first), empty)

    for e in (await session.execute(entries)).mappings():
        m = month(e["teacher_id"], e["day"].replace(day=1))
        m["minutes"] += e["minutes"]
        m["entries"].append(dict(e))
    for x in (await session.execute(pay)).mappings():
        month(x["teacher_id"], x["month"])["pay"] = dict(x)
    return out


async def is_on(session: AsyncSession, teacher_id: int) -> bool:
    stmt = select(timesheet_access_t).where(timesheet_access_t.c.teacher_id == teacher_id)
    return (await session.execute(stmt)).first() is not None


async def mine(session: AsyncSession, teacher_id: int) -> dict:
    months = (await _months(session, teacher_id)).values()
    latest = sorted(months, key=lambda m: m["month"], reverse=True)[:MONTHS_SHOWN]
    return {"enabled": await is_on(session, teacher_id), "months": latest}


async def has_page(session: AsyncSession, teacher_id: int) -> bool:
    """On now, or there's something from before to read."""
    if await is_on(session, teacher_id):
        return True
    for table in (time_entries_t, teacher_pay_t):
        if (await session.execute(select(table.c.teacher_id).where(table.c.teacher_id == teacher_id).limit(1))).first():
            return True
    return False


async def for_principal(session: AsyncSession, month: date) -> list[dict]:
    """Every active teacher for one month, plus anyone with hours or pay in it."""
    first = month.replace(day=1)
    t, p, a = time_entries_t, teacher_pay_t, timesheet_access_t
    span = month_of(first)
    has_hours = select(t.c.id).where(t.c.teacher_id == users_t.c.id, t.c.day.between(span.start, span.end)).exists()
    has_pay = select(p.c.month).where(p.c.teacher_id == users_t.c.id, p.c.month == first).exists()
    active_teacher = and_(users_t.c.role == Role.TEACHER, users_t.c.is_active.is_(True))
    stmt = (
        select(users_t.c.id, users_t.c.first_name, users_t.c.last_name, a.c.teacher_id.is_not(None).label("enabled"))
        .outerjoin(a, a.c.teacher_id == users_t.c.id)
        .where(or_(active_teacher, has_hours, has_pay))
        .order_by(func.lower(users_t.c.last_name), func.lower(users_t.c.first_name))
    )
    teachers = (await session.execute(stmt)).all()
    months = await _months(session, *(x.id for x in teachers), only=first)
    empty = {"month": first, "minutes": 0, "entries": [], "pay": None}
    return [
        {
            **months.get((x.id, first), empty),
            "teacher_id": x.id,
            "name": f"{x.first_name} {x.last_name}",
            "enabled": x.enabled,
        }
        for x in teachers
    ]


async def waiting(session: AsyncSession) -> int:
    """Finished months with hours but no payment yet, over all teachers."""
    t, p = time_entries_t, teacher_pay_t
    first = func.date_trunc("month", t.c.day)
    paid = select(p.c.month).where(p.c.teacher_id == t.c.teacher_id, p.c.month == func.date(first)).exists()
    months = (
        select(t.c.teacher_id, first)
        .where(t.c.day < clock.school_today().replace(day=1), ~paid)
        .distinct()
        .subquery("months")
    )
    return (await session.execute(select(func.count()).select_from(months))).scalar_one()
