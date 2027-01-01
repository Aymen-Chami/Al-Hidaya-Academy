from datetime import date

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    archives_t,
    attendance_t,
    classes_t,
    enrollments_t,
    homework_done_t,
    newsletters_t,
    students_t,
    users_t,
)
from app.models.enums import ACTIVE_STATUSES, AttendanceStatus, EnrollmentStatus
from app.models.user import teacher_label
from app.services.queries.common import seat_counts, teacher_ref
from app.services.queries.community import day_off, newest_published


async def newsletter_status(session: AsyncSession, sunday: date, *, teacher_id: int | None) -> list[dict]:
    """Every class (or one teacher's) with its newsletter for that Sunday, and whether it's missing.

    School was open that Sunday if any attendance was taken, so holidays never count as missing, nor
    does a day the calendar marks "No class". A
    class marked "Other" throughout didn't meet, so it owes nothing either."""
    met = attendance_t.c.status != AttendanceStatus.OTHER
    by_class = {
        r.class_id: r.met
        for r in await session.execute(
            select(attendance_t.c.class_id, func.bool_or(met).label("met"))
            .where(attendance_t.c.day == sunday)
            .group_by(attendance_t.c.class_id)
        )
    }
    school_open = any(by_class.values()) and await day_off(session, sunday) is None
    seats = seat_counts()
    stmt = (
        select(
            classes_t.c.id,
            classes_t.c.name,
            classes_t.c.period,
            classes_t.c.teacher_id,
            users_t.c.first_name,
            users_t.c.last_name,
            users_t.c.display_name,
            func.coalesce(seats.c.n, 0).label("students"),
            newsletters_t.c.covered,
            newsletters_t.c.homework,
            newsletters_t.c.updated_at,
        )
        .select_from(
            classes_t.outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
            .outerjoin(seats, seats.c.class_id == classes_t.c.id)
            .outerjoin(
                newsletters_t, and_(newsletters_t.c.class_id == classes_t.c.id, newsletters_t.c.sunday == sunday)
            )
        )
        .order_by(classes_t.c.period, classes_t.c.sort_order, classes_t.c.id)
    )
    if teacher_id is not None:
        stmt = stmt.where(classes_t.c.teacher_id == teacher_id)
    ticks, published = await homework_ticks(session, sunday), sunday <= newest_published()
    return [
        {
            "id": r.id,
            "ticks": ticks.get((r.id, sunday), {"done": [], "not_yet": []}) if r.homework and published else None,
            "name": r.name,
            "period": r.period,
            "teacher": teacher_ref(r.teacher_id, r.first_name, r.last_name, r.display_name),
            "covered": r.covered,
            "homework": r.homework,
            "updated_at": r.updated_at,
            "missing": bool(
                school_open and by_class.get(r.id, True) and r.covered is None and r.teacher_id and r.students
            ),
        }
        for r in await session.execute(stmt)
    ]


async def homework_ticks(session: AsyncSession, since: date) -> dict:
    """(class, Sunday) -> who ticked that homework and who hasn't, for homework parents can see. Children
    without a parent's account aren't counted, because nobody could tick it for them."""
    n, s, e, d = newsletters_t.c, students_t.c, enrollments_t.c, homework_done_t.c
    stmt = (
        select(n.class_id, n.sunday, s.first_name, s.last_name, d.student_id.is_not(None).label("done"))
        .join(enrollments_t, e.class_id == n.class_id)
        .join(students_t, s.id == e.student_id)
        .outerjoin(homework_done_t, and_(d.newsletter_id == n.id, d.student_id == s.id))
        .where(
            n.homework.is_not(None),
            n.sunday.between(since, newest_published()),
            e.status == EnrollmentStatus.APPROVED,
            s.family_id.is_not(None),
        )
        .order_by(func.lower(s.last_name), func.lower(s.first_name), s.id)
    )
    out: dict[tuple[int, date], dict[str, list[str]]] = {}
    for r in await session.execute(stmt):
        entry = out.setdefault((r.class_id, r.sunday), {"done": [], "not_yet": []})
        entry["done" if r.done else "not_yet"].append(f"{r.first_name} {r.last_name}")
    return out


async def family_newsletters(session: AsyncSession, family_id: int, limit: int = 40) -> list[dict]:
    """Newsletters of the classes this family's children are in, newest Sunday first. Like class announcements,
    they start again with a new school year, because the class then has different children."""
    last_reset = (await session.execute(select(func.max(archives_t.c.created_at)))).scalar_one()
    my_classes = (
        select(enrollments_t.c.class_id)
        .join(students_t, students_t.c.id == enrollments_t.c.student_id)
        .where(students_t.c.family_id == family_id, enrollments_t.c.status.in_(ACTIVE_STATUSES))
    )
    rows = await session.execute(
        select(
            newsletters_t.c.id,
            newsletters_t.c.class_id,
            newsletters_t.c.sunday,
            newsletters_t.c.covered,
            newsletters_t.c.homework,
            classes_t.c.name.label("class_name"),
            classes_t.c.period,
            users_t.c.first_name,
            users_t.c.last_name,
            users_t.c.display_name,
        )
        .join(classes_t, classes_t.c.id == newsletters_t.c.class_id)
        .outerjoin(users_t, users_t.c.id == newsletters_t.c.author_id)
        .where(
            newsletters_t.c.class_id.in_(my_classes),
            newsletters_t.c.sunday <= newest_published(),
            *([newsletters_t.c.created_at > last_reset] if last_reset else []),
        )
        .order_by(newsletters_t.c.sunday.desc(), classes_t.c.period, classes_t.c.sort_order)
        .limit(limit)
    )
    return [
        {**r, "teacher": teacher_label(r["first_name"], r["last_name"], r["display_name"]) if r["first_name"] else None}
        for r in rows.mappings()
    ]
