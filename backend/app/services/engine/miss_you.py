"""A friendly email to parents who haven't opened the portal for a while. Off until the Principal turns it on."""

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.models import enrollments_t, portal_settings_t, portal_visits_t, stars_t, students_t, users_t
from app.models.enums import ACTIVE_STATUSES, Role
from app.services.engine.tx import Actor, EngineTx, first_time
from app.services.queries.teaching import school_days
from app.services.queries.visits import KEY, miss_you_days, reminders

THURSDAY, FRIDAY = 3, 4  # away from Tuesday's newsletter email, and before Sunday
AT_HOUR = 17
MOST_IN_A_ROW = 3


async def save_settings(tx: EngineTx, actor: Actor, days: int | None) -> None:
    stmt = pg_insert(portal_settings_t).values(id=1, miss_you_days=days)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_={"miss_you_days": days}))
    tx.audit(actor, "portal.reminder_saved", "portal", None, days=days)


async def remind_quiet_parents(tx: EngineTx) -> int:
    """On Thursday evening. Parents with a child in class who have been away for the chosen number of days get
    one, then another each time that many days pass, three at most until they come back. Nothing goes out
    during a school break."""
    days, now = await miss_you_days(tx.session), clock.school_now()
    # Friday morning is for when the server was down on Thursday.
    open_from = {THURSDAY: AT_HOUR, FRIDAY: 9}.get(now.weekday(), 24)
    if not days or now.hour < open_from:
        return 0
    wait, today, zone = timedelta(days=days), now.date(), now.tzinfo
    if not any(day >= today - wait for day in await school_days(tx.session, 1)):
        return 0
    u, s, v = users_t.c, students_t.c, portal_visits_t.c
    since = await tx.session.scalar(select(func.min(v.day)))
    last = select(v.user_id, func.max(v.last_at).label("at")).group_by(v.user_id).subquery()
    enrolled = select(enrollments_t.c.student_id).where(enrollments_t.c.status.in_(ACTIVE_STATUSES))
    rows = await tx.session.execute(
        select(u.id, u.email, u.first_name, u.created_at, last.c.at, s.id.label("student_id"))
        .add_columns(s.first_name.label("child"))
        .join(students_t, s.family_id == u.id)
        .outerjoin(last, last.c.user_id == u.id)
        .where(u.role == Role.FAMILY, u.is_active.is_(True), s.id.in_(enrolled))
        .order_by(u.id, s.id)
    )
    families: dict[int, list] = defaultdict(list)
    for r in rows:
        families[r.id].append(r)
    sent_before = await reminders(tx.session)
    sent = 0
    for user_id, children in families.items():
        r = children[0]
        # Before visits were counted nobody knows, so the wait starts there at the earliest.
        seen: datetime = r.at or r.created_at
        away_from: date = max(seen.astimezone(zone).date(), since or today)
        already = [d for d in sent_before.get(user_id, []) if d > away_from]
        if len(already) >= MOST_IN_A_ROW or today - max([away_from, *already]) < wait:
            continue
        if not await first_time(tx, f"{KEY}{user_id}:{today}"):
            continue
        st = stars_t.c
        stmt = select(st.student_id, func.sum(st.stars)).where(st.student_id.in_([c.student_id for c in children]))
        if r.at:
            stmt = stmt.where(st.created_at > r.at)
        new = dict((await tx.session.execute(stmt.group_by(st.student_id))).tuples().all())
        stars = [{"child": c.child, "stars": int(new[c.student_id])} for c in children if new.get(c.student_id)]
        tx.email(r.email, "miss_you", first_name=r.first_name, visited=bool(r.at), stars=stars)
        sent += 1
    return sent
