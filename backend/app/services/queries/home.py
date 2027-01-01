"""The week at home: what parents find on their Home page, and what brings them back to it."""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models import (
    attendance_t,
    classes_t,
    enrollments_t,
    home_stars_t,
    homework_done_t,
    stars_t,
    students_t,
    teacher_thanks_t,
    users_t,
    value_weeks_t,
)
from app.models.enums import ACTIVE_STATUSES, GROWTH, EnrollmentStatus
from app.models.user import teacher_label
from app.services.queries.community import newest_published
from app.services.queries.newsletter import family_newsletters
from app.services.queries.progress import sunday_of
from app.services.queries.reports import COUNTED

FIRST_TURN = date(2027, 1, 3)  # a Sunday: the six values take turns from here, in the order of GROWTH
WEEK = timedelta(days=7)
WEEKS_AHEAD = 5
THANKS_SHOWN = timedelta(days=30)


async def value_weeks(session: AsyncSession, first: date, count: int = 1) -> list[dict]:
    """The value for each Sunday: the one the Principal chose, or whose turn it is. `turn` counts the weeks, so
    the ideas shown with a value change each time it comes back."""
    sundays = [first + i * WEEK for i in range(count)]
    v, values = value_weeks_t.c, list(GROWTH)
    chosen = {r.sunday: r for r in await session.execute(select(value_weeks_t).where(v.sunday.in_(sundays)))}
    out = []
    for sunday in sundays:
        row, turn = chosen.get(sunday), (sunday - FIRST_TURN).days // 7
        out.append(
            {
                "sunday": sunday,
                "value": (row and row.value) or values[turn % len(values)],
                "chosen": bool(row and row.value),
                "note": row.note if row else None,
                "turn": turn // len(values),
            }
        )
    return out


async def family_week(session: AsyncSession, family_id: int) -> dict:
    """From one Tuesday morning to the next, like the newsletter: each child's classes, stars and home stars."""
    sunday, today, s, e = newest_published(), clock.school_today(), students_t.c, enrollments_t.c
    stmt = (
        select(s.id.label("student_id"), s.first_name, classes_t.c.id, classes_t.c.name, classes_t.c.teacher_id)
        .add_columns(users_t.c.first_name.label("t_first"), users_t.c.last_name.label("t_last"))
        .add_columns(users_t.c.display_name.label("t_display"))
        .join(enrollments_t, e.student_id == s.id)
        .join(classes_t, classes_t.c.id == e.class_id)
        .outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
        .where(s.family_id == family_id, e.status == EnrollmentStatus.APPROVED)
        .order_by(s.id, classes_t.c.period)
    )
    rows = (await session.execute(stmt)).all()
    covered = {
        n["class_id"]: n["covered"] for n in await family_newsletters(session, family_id) if n["sunday"] == sunday
    }
    ids = {r.student_id for r in rows}
    zone, h, st = clock.school_now().tzinfo, home_stars_t.c, stars_t.c
    earned: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    stmt = select(st.student_id, st.reason, st.stars, st.created_at).where(
        st.student_id.in_(ids), st.created_at >= clock.utcnow() - 3 * WEEK
    )
    for r in await session.execute(stmt):
        if r.created_at.astimezone(zone).date() >= sunday and r.reason in GROWTH:
            earned[r.student_id][r.reason] += r.stars
    home: dict[int, list] = defaultdict(list)
    for r in await session.execute(select(home_stars_t).where(h.student_id.in_(ids), h.day >= sunday_of(today))):
        home[r.student_id].append({"day": r.day, "value": r.value})
    children: dict[int, dict] = {}
    teachers: dict[int, str] = {}
    for r in rows:
        child = children.setdefault(
            r.student_id,
            {
                "student_id": r.student_id,
                "first_name": r.first_name,
                "classes": [],
                "stars": [{"value": v, "stars": n} for v in GROWTH if (n := earned[r.student_id][v])],
                "home": home[r.student_id],
            },
        )
        child["classes"].append({"id": r.id, "name": r.name, "covered": covered.get(r.id)})
        if r.teacher_id and r.teacher_id != family_id:
            teachers[r.teacher_id] = teacher_label(r.t_first, r.t_last, r.t_display)
    t = teacher_thanks_t.c
    stmt = select(t.teacher_id).where(t.family_id == family_id, t.sunday == sunday_of(today))
    thanked = set((await session.execute(stmt)).scalars())
    return {
        "sunday": sunday,
        "today": today,
        "value": (await value_weeks(session, sunday))[0],
        "children": list(children.values()),
        "teachers": [{"id": i, "name": name, "thanked": i in thanked} for i, name in teachers.items()],
        "streak": await streak(session, family_id),
    }


async def streak(session: AsyncSession, family_id: int) -> dict:
    """Weeks in a row with homework ticked or a home star. A week without school doesn't end it, and this week
    still has time."""
    zone, kids = clock.school_now().tzinfo, select(students_t.c.id).where(students_t.c.family_id == family_id)
    done = select(homework_done_t.c.created_at).where(homework_done_t.c.student_id.in_(kids))
    active = {sunday_of(at.astimezone(zone).date()) for at in (await session.execute(done)).scalars()}
    seen = select(home_stars_t.c.day.distinct()).where(home_stars_t.c.student_id.in_(kids))
    active |= {sunday_of(day) for day in (await session.execute(seen)).scalars()}
    this_week = sunday_of(clock.school_today())
    weeks = int(this_week in active)
    if active:
        days = select(attendance_t.c.day.distinct()).where(
            attendance_t.c.status.in_(COUNTED), attendance_t.c.day >= min(active)
        )
        school = {sunday_of(day) for day in (await session.execute(days)).scalars()}
        week = this_week - WEEK
        while week >= min(active) and (week in active or week not in school):
            weeks += week in active
            week -= WEEK
    return {"weeks": weeks, "this_week": this_week in active}


async def teachers_of(session: AsyncSession, family_id: int) -> set[int]:
    e = enrollments_t.c
    stmt = (
        select(classes_t.c.teacher_id)
        .join(enrollments_t, e.class_id == classes_t.c.id)
        .join(students_t, students_t.c.id == e.student_id)
        .where(students_t.c.family_id == family_id, e.status.in_(ACTIVE_STATUSES), classes_t.c.teacher_id != family_id)
    )
    return set((await session.execute(stmt)).scalars())


async def my_thanks(session: AsyncSession, teacher_id: int) -> list[dict]:
    """Who thanked this teacher lately, newest first."""
    t, u = teacher_thanks_t.c, users_t.c
    name = func.concat(u.first_name, " ", u.last_name).label("name")
    stmt = (
        select(name, t.created_at)
        .join(users_t, u.id == t.family_id)
        .where(t.teacher_id == teacher_id, t.created_at >= clock.utcnow() - THANKS_SHOWN)
        .order_by(t.created_at.desc())
    )
    return [dict(r) for r in (await session.execute(stmt)).mappings()]
