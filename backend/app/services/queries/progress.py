"""Progress as a class sheet (staff) and as one child's report (staff and that child's parent)."""

from datetime import date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.school_year import school_year_of
from app.models import (
    attendance_t,
    classes_t,
    comments_t,
    enrollments_t,
    home_stars_t,
    redemptions_t,
    skill_entries_t,
    skills_t,
    stars_t,
    students_t,
    users_t,
)
from app.models.enums import ACTIVE_STATUSES, FAMILY_ATTENDANCE_STATUSES, GROWTH, AttendanceStatus
from app.models.user import teacher_label
from app.services.engine.progress import STARS_PER_POINT, points_of


async def class_progress(session: AsyncSession, class_id: int, *, teacher_id: int | None) -> dict | None:
    """The class's skills, and each current student with their levels and points."""
    stmt = select(classes_t.c.id, classes_t.c.name, classes_t.c.period).where(classes_t.c.id == class_id)
    if teacher_id is not None:
        stmt = stmt.where(classes_t.c.teacher_id == teacher_id)
    cls = (await session.execute(stmt)).mappings().first()
    if cls is None:
        return None
    skills = [
        dict(r)
        for r in (
            await session.execute(
                select(skills_t.c.id, skills_t.c.name).where(skills_t.c.class_id == class_id).order_by(skills_t.c.id)
            )
        ).mappings()
    ]
    rows = (
        await session.execute(
            select(students_t.c.id, students_t.c.first_name, students_t.c.last_name)
            .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
            .where(enrollments_t.c.class_id == class_id, enrollments_t.c.status.in_(ACTIVE_STATUSES))
            .order_by(students_t.c.last_name, students_t.c.first_name, students_t.c.id)
        )
    ).all()
    ids = [r.id for r in rows]

    async def totals(table, column) -> dict[int, int]:
        stmt = select(table.c.student_id, func.sum(column)).where(table.c.student_id.in_(ids))
        return dict((await session.execute(stmt.group_by(table.c.student_id))).all())

    stars, used = await totals(stars_t, stars_t.c.stars), await totals(redemptions_t, redemptions_t.c.points)
    this_week = select(stars_t.c.student_id, func.sum(stars_t.c.stars)).where(
        stars_t.c.student_id.in_(ids), stars_t.c.class_id == class_id, stars_t.c.created_at >= week_start()
    )
    week = dict((await session.execute(this_week.group_by(stars_t.c.student_id))).all())
    latest = (
        select(skill_entries_t.c.student_id, skill_entries_t.c.skill_id, skill_entries_t.c.level)
        .distinct(skill_entries_t.c.student_id, skill_entries_t.c.skill_id)
        .where(skill_entries_t.c.skill_id.in_([s["id"] for s in skills]), skill_entries_t.c.student_id.in_(ids))
        .order_by(skill_entries_t.c.student_id, skill_entries_t.c.skill_id, skill_entries_t.c.id.desc())
    )
    levels: dict[int, list[dict]] = {}
    for r in await session.execute(latest):
        levels.setdefault(r.student_id, []).append({"skill_id": r.skill_id, "level": r.level})
    return {
        **cls,
        "skills": skills,
        "students": [
            {
                "student_id": r.id,
                "first_name": r.first_name,
                "last_name": r.last_name,
                "stars": stars.get(r.id, 0),
                "stars_week": week.get(r.id, 0),
                "points_left": stars.get(r.id, 0) // STARS_PER_POINT - used.get(r.id, 0),
                "levels": levels.get(r.id, []),
            }
            for r in rows
        ],
    }


def sunday_of(day: date) -> date:
    return day - timedelta(days=(day.weekday() + 1) % 7)


def week_start() -> datetime:
    """The latest Sunday, when the school's week begins."""
    return datetime.combine(sunday_of(clock.school_today()), time.min, clock.school_now().tzinfo)


async def _growth(session: AsyncSession, student_id: int, start: date, end: date, mine: list) -> dict:
    """The child's stars per value: this week, in the report's dates, and this school year."""
    zone, today = clock.school_now().tzinfo, clock.school_today()
    year, this_week = school_year_of(today), sunday_of(today)
    stmt = (
        select(stars_t.c.stars, stars_t.c.reason, stars_t.c.created_at)
        .outerjoin(classes_t, classes_t.c.id == stars_t.c.class_id)
        .where(stars_t.c.student_id == student_id, *mine)
    )
    rows = [(r.stars, r.reason, r.created_at.astimezone(zone).date()) for r in await session.execute(stmt)]

    def total(keep, reason=None) -> int:
        return sum(n for n, why, day in rows if keep(day) and (reason is None or why == reason))

    def in_week(day: date) -> bool:
        return this_week <= day <= today

    def in_range(day: date) -> bool:
        return start <= day <= end

    def in_year(day: date) -> bool:
        return year.start <= day <= year.end

    given = [(sunday_of(day), n) for n, _, day in rows if in_year(day)]
    weeks, so_far = [], 0
    if given:
        sunday = min(s for s, _ in given)
        while sunday <= this_week:
            stars = sum(n for s, n in given if s == sunday)
            so_far += stars
            weeks.append({"sunday": sunday, "stars": stars, "total": so_far})
            sunday += timedelta(days=7)
    h = home_stars_t.c
    seen = select(h.value, func.count()).where(h.student_id == student_id, h.day.between(start, end)).group_by(h.value)
    home = dict((await session.execute(seen)).tuples().all())
    return {
        "week": total(in_week),
        "year": total(in_year),
        "values": [
            {
                "value": v,
                "home": home.get(v, 0),
                "week": total(in_week, v),
                "stars": total(in_range, v),
                "year": total(in_year, v),
            }
            for v in GROWTH
        ],
        "other": sum(n for n, why, day in rows if in_range(day) and why not in GROWTH),
        "weeks": weeks,
    }


async def may_view(session: AsyncSession, student_id: int, *, user_id: int, is_staff: bool) -> dict | None:
    """The child's name if this person may see their report: staff, their parent, or their teacher."""
    row = (
        (
            await session.execute(
                select(students_t.c.id, students_t.c.first_name, students_t.c.last_name, students_t.c.family_id).where(
                    students_t.c.id == student_id
                )
            )
        )
        .mappings()
        .first()
    )
    if row is None:
        return None
    if is_staff or row["family_id"] == user_id:
        return dict(row)
    teaches = await session.execute(
        select(classes_t.c.id)
        .join(enrollments_t, enrollments_t.c.class_id == classes_t.c.id)
        .where(
            classes_t.c.teacher_id == user_id,
            enrollments_t.c.student_id == student_id,
            enrollments_t.c.status.in_(ACTIVE_STATUSES),
        )
    )
    return dict(row) if teaches.first() else None


def _attendance(counts: dict[AttendanceStatus, int]) -> dict:
    """Totals per status and the share of times the child came."""
    n = {s: counts.get(s, 0) for s in FAMILY_ATTENDANCE_STATUSES}
    came = n[AttendanceStatus.ON_TIME] + n[AttendanceStatus.TARDY]
    total = came + n[AttendanceStatus.ABSENT]
    return {**{s.value: v for s, v in n.items()}, "rate": round(100 * came / total) if total else None}


async def student_report(
    session: AsyncSession, student: dict, start: date, end: date, *, only_teacher_id: int | None = None
) -> dict:
    """Attendance, stars, prizes, levels and comments between two dates (inclusive), plus the points
    balance as of now. `only_teacher_id` limits it to one teacher's classes
    and those the child has left (points stay overall)."""
    zone = clock.school_now().tzinfo
    since = datetime.combine(start, time.min, zone)
    until = datetime.combine(end + timedelta(days=1), time.min, zone)
    sid = student["id"]
    mine = []
    if only_teacher_id is not None:
        # And the classes the child has left, so a new teacher sees how far they had come.
        in_now = select(enrollments_t.c.class_id).where(
            enrollments_t.c.student_id == sid, enrollments_t.c.status.in_(ACTIVE_STATUSES)
        )
        mine = [or_(classes_t.c.teacher_id == only_teacher_id, classes_t.c.id.not_in(in_now))]

    def entries(table, *columns):
        return (
            select(
                table.c.id,
                table.c.created_at,
                table.c.created_by,
                *columns,
                classes_t.c.id.label("class_id"),
                classes_t.c.name.label("class_name"),
                users_t.c.first_name,
                users_t.c.last_name,
                users_t.c.display_name,
            )
            .outerjoin(users_t, users_t.c.id == table.c.created_by)
            .where(table.c.student_id == sid, table.c.created_at >= since, table.c.created_at < until, *mine)
            .order_by(table.c.id.desc())
        )

    async def load(stmt) -> list[dict]:
        out = []
        for r in (await session.execute(stmt)).mappings():
            row = dict(r)
            names = row.pop("first_name"), row.pop("last_name"), row.pop("display_name")
            row["teacher"] = teacher_label(*names) if names[0] else None
            out.append(row)
        return out

    def by_class(table, *columns):
        return entries(table, *columns).outerjoin_from(table, classes_t, classes_t.c.id == table.c.class_id)

    marks: dict[int, dict[AttendanceStatus, int]] = {}  # class -> status -> how often
    for r in await session.execute(
        select(attendance_t.c.class_id, attendance_t.c.status, func.count().label("n"))
        .join(classes_t, classes_t.c.id == attendance_t.c.class_id)
        .where(
            attendance_t.c.student_id == sid,
            attendance_t.c.day.between(start, end),
            attendance_t.c.status.in_(FAMILY_ATTENDANCE_STATUSES),
            *mine,
        )
        .group_by(attendance_t.c.class_id, attendance_t.c.status)
    ):
        marks.setdefault(r.class_id, {})[r.status] = r.n

    # Each skill with its history, oldest level first, so progress reads left to right.
    skills: dict[int, dict] = {}
    skill_rows = entries(
        skill_entries_t,
        skill_entries_t.c.skill_id,
        skill_entries_t.c.level,
        skill_entries_t.c.note,
        skills_t.c.name.label("skill"),
    )
    skill_rows = skill_rows.join_from(skill_entries_t, skills_t, skills_t.c.id == skill_entries_t.c.skill_id).join(
        classes_t, classes_t.c.id == skills_t.c.class_id
    )
    for r in reversed(await load(skill_rows)):
        s = skills.setdefault(
            r["skill_id"], {"name": r["skill"], "class_id": r["class_id"], "class_name": r["class_name"], "history": []}
        )
        s["history"].append({"level": r["level"], "note": r["note"], "created_at": r["created_at"]})

    stars = await load(by_class(stars_t, stars_t.c.stars, stars_t.c.reason))
    comments = await load(by_class(comments_t, comments_t.c.body))

    # A section per class: those the child is in now, even with nothing recorded, and any other with something.
    now_in = select(enrollments_t.c.class_id).where(
        enrollments_t.c.student_id == sid, enrollments_t.c.status.in_(ACTIVE_STATUSES)
    )
    others = {*marks, *(x["class_id"] for x in (*stars, *comments, *skills.values()))} - {None}
    c = classes_t.c
    found = await session.execute(
        select(c.id, c.name, c.period, users_t.c.first_name, users_t.c.last_name, users_t.c.display_name)
        .outerjoin(users_t, users_t.c.id == c.teacher_id)
        .where(or_(c.id.in_(now_in), c.id.in_(others)), *mine)
        .order_by(c.period, c.sort_order, c.id)
    )
    classes = [
        {
            "id": r.id,
            "name": r.name,
            "period": r.period,
            "teacher": teacher_label(r.first_name, r.last_name, r.display_name) if r.first_name else None,
            "attendance": _attendance(marks.get(r.id, {})),
            "stars": sum(x["stars"] for x in stars if x["class_id"] == r.id),
            "skills": [],
            "comments": [x for x in comments if x["class_id"] == r.id],
        }
        for r in found
    ]
    asked = select(skills_t).where(skills_t.c.class_id.in_([x["id"] for x in classes])).order_by(skills_t.c.id)
    sections = {x["id"]: x for x in classes}
    for k in await session.execute(asked):
        history = skills[k.id]["history"] if k.id in skills else []
        sections[k.class_id]["skills"].append({"name": k.name, "history": history})
    overall = {s: sum(m.get(s, 0) for m in marks.values()) for s in FAMILY_ATTENDANCE_STATUSES}
    return {
        "student": {k: student[k] for k in ("id", "first_name", "last_name")},
        "start": start,
        "end": end,
        "attendance": _attendance(overall),
        "classes": classes,
        "growth": await _growth(session, sid, start, end, mine),
        "points": await points_of(session, sid),
        "stars_in_range": sum(s["stars"] for s in stars),
        "stars": stars,
        "redemptions": await load(by_class(redemptions_t, redemptions_t.c.points, redemptions_t.c.prize)),
        "skills": list(skills.values()),
        "comments": comments,
    }
