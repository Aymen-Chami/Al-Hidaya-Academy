"""Who uses the portal and how often. The app reports a visit when it's opened or looked at again; what
people do in it isn't recorded here."""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models import portal_settings_t, portal_visits_t, reminders_sent_t, users_t
from app.services.queries.progress import sunday_of

NEW_VISIT_AFTER = timedelta(minutes=30)
RECENT = timedelta(days=30)
WEEKS = 12
KEY = "miss-you:"
KEEP = timedelta(days=400)


async def record_visit(session: AsyncSession, user_id: int) -> None:
    """Coming back within half an hour is still the same visit."""
    v, now = portal_visits_t.c, clock.utcnow()
    stmt = pg_insert(portal_visits_t).values(user_id=user_id, day=clock.school_today(), visits=1, last_at=now)
    visits = case((v.last_at < now - NEW_VISIT_AFTER, v.visits + 1), else_=v.visits)
    await session.execute(
        stmt.on_conflict_do_update(index_elements=["user_id", "day"], set_={"visits": visits, "last_at": now})
    )


async def miss_you_days(session: AsyncSession) -> int | None:
    return await session.scalar(select(portal_settings_t.c.miss_you_days))


async def reminders(session: AsyncSession) -> dict[int, list[date]]:
    """user -> the days they got the "we miss you" email"""
    out: dict[int, list[date]] = defaultdict(list)
    for key in (
        await session.execute(select(reminders_sent_t.c.key).where(reminders_sent_t.c.key.like(f"{KEY}%")))
    ).scalars():
        user_id, day = key.removeprefix(KEY).split(":")
        out[int(user_id)].append(date.fromisoformat(day))
    return out


async def portal_use(session: AsyncSession) -> dict:
    """Every active account with its last visit and the last 30 days, and how many people came each week."""
    v, u, today = portal_visits_t.c, users_t.c, clock.school_today()
    recent = v.day > today - RECENT
    stmt = (
        select(u.id, u.first_name, u.last_name, u.role, func.max(v.last_at).label("last_at"))
        .add_columns(func.count(v.day).filter(recent).label("days"))
        .add_columns(func.coalesce(func.sum(v.visits).filter(recent), 0).label("visits"))
        .outerjoin(portal_visits_t, v.user_id == u.id)
        .where(u.is_active.is_(True))
        .group_by(u.id)
    )
    emailed = await reminders(session)
    people = [
        {**r, "reminded": max(emailed.get(r["id"], []), default=None)} for r in (await session.execute(stmt)).mappings()
    ]
    first_week = sunday_of(today) - timedelta(days=7 * (WEEKS - 1))
    stmt = select(v.user_id, v.day, u.role).join(users_t, u.id == v.user_id).where(v.day >= first_week)
    seen = {(r.user_id, sunday_of(r.day), r.role) for r in await session.execute(stmt.where(u.is_active.is_(True)))}
    weeks = sorted({sunday for _, sunday, _ in seen})
    return {
        "since": await session.scalar(select(func.min(v.day))),
        "miss_you_days": await miss_you_days(session),
        "people": people,
        "weeks": [
            {"sunday": w, "role": role, "people": sum(1 for _, s, r in seen if s == w and r == role)}
            for w in weeks
            for role in sorted({r for _, _, r in seen})
        ],
    }
