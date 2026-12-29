"""The numbers behind the charts on the staff Home page."""

from datetime import date

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models import attendance_t, charges_t, classes_t, payments_t, users_t
from app.models.enums import AttendanceStatus
from app.services.queries.common import seat_counts, teacher_ref

LAST_DAYS = 10


async def attendance_by_day(session: AsyncSession) -> list[dict]:
    """The last days with marks, oldest first. "Other" (no class) isn't counted."""
    counted = (AttendanceStatus.ON_TIME, AttendanceStatus.TARDY, AttendanceStatus.ABSENT)
    n = {s.value: func.count(case((attendance_t.c.status == s, 1))).label(s.value) for s in counted}
    stmt = (
        select(attendance_t.c.day, *n.values())
        .where(attendance_t.c.status.in_(counted))
        .group_by(attendance_t.c.day)
        .order_by(attendance_t.c.day.desc())
        .limit(LAST_DAYS)
    )
    return [dict(r) for r in reversed((await session.execute(stmt)).mappings().all())]


async def class_sizes(session: AsyncSession) -> list[dict]:
    """Children holding a seat in each class that has any, fullest first."""
    seats = seat_counts()
    stmt = (
        select(classes_t, seats.c.n, users_t.c.first_name, users_t.c.last_name, users_t.c.display_name)
        .join(seats, seats.c.class_id == classes_t.c.id)
        .outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
        .order_by(seats.c.n.desc(), classes_t.c.period, classes_t.c.sort_order)
    )
    out = []
    for r in (await session.execute(stmt)).mappings():
        teacher = teacher_ref(r["teacher_id"], r["first_name"], r["last_name"], r["display_name"])
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "period": r["period"],
                "teacher": teacher and teacher["label"],
                "students": r["n"],
                "capacity": r["capacity"],
            }
        )
    return out


async def tuition_by_month(session: AsyncSession) -> list[dict]:
    """This school year (September to August): billed and paid, by the month each charge is due."""
    today = clock.school_today()
    start = date(today.year if today.month >= 9 else today.year - 1, 9, 1)
    paid = (
        select(payments_t.c.charge_id, func.sum(payments_t.c.amount_cents).label("paid"))
        .group_by(payments_t.c.charge_id)
        .subquery("paid")
    )
    months: dict[date, dict] = {}
    rows = await session.execute(
        select(charges_t.c.due_date, charges_t.c.amount_cents, func.coalesce(paid.c.paid, 0).label("paid"))
        .outerjoin(paid, paid.c.charge_id == charges_t.c.id)
        .where(charges_t.c.due_date >= start, charges_t.c.due_date < date(start.year + 1, 9, 1))
        .where(charges_t.c.amount_cents > 0)
        .order_by(charges_t.c.due_date)
    )
    for r in rows:
        m = months.setdefault(r.due_date.replace(day=1), {"billed_cents": 0, "paid_cents": 0})
        m["billed_cents"] += r.amount_cents
        m["paid_cents"] += min(int(r.paid), r.amount_cents)
    return [{"month": k, **v} for k, v in months.items()]
