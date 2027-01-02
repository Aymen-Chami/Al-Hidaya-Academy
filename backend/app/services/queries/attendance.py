"""Attendance as staff/teachers see it (per class) and as families see it (their children only)."""

from datetime import date

from sqlalchemy import RowMapping, and_, exists, func, or_, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import attendance_t, classes_t, enrollments_t, students_t, users_t
from app.models.enums import ACTIVE_STATUSES, FAMILY_ATTENDANCE_STATUSES
from app.services.queries.common import seat_counts, teacher_ref


async def attendance_classes(session: AsyncSession, *, teacher_id: int | None, day: date | None = None) -> list[dict]:
    """Every class, or only those taught by `teacher_id`, with how many current students are marked on `day`."""
    seats = seat_counts()
    marked = (
        select(attendance_t.c.class_id, func.count().label("n"))
        .join(
            enrollments_t,
            and_(
                enrollments_t.c.class_id == attendance_t.c.class_id,
                enrollments_t.c.student_id == attendance_t.c.student_id,
                enrollments_t.c.status.in_(ACTIVE_STATUSES),
            ),
        )
        .where(attendance_t.c.day == day)
        .group_by(attendance_t.c.class_id)
        .subquery("marked")
    )
    stmt = (
        select(
            classes_t.c.id,
            classes_t.c.name,
            classes_t.c.period,
            classes_t.c.teacher_id,
            users_t.c.first_name,
            users_t.c.last_name,
            users_t.c.display_name,
            func.coalesce(seats.c.n, 0).label("student_count"),
            func.coalesce(marked.c.n, 0).label("marked_count"),
        )
        .select_from(
            classes_t.outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
            .outerjoin(seats, seats.c.class_id == classes_t.c.id)
            .outerjoin(marked, marked.c.class_id == classes_t.c.id)
        )
        .order_by(classes_t.c.period, classes_t.c.sort_order, classes_t.c.id)
    )
    if teacher_id is not None:
        stmt = stmt.where(classes_t.c.teacher_id == teacher_id)
    return [
        {
            "id": r.id,
            "name": r.name,
            "period": r.period,
            "teacher": teacher_ref(r.teacher_id, r.first_name, r.last_name, r.display_name),
            "student_count": r.student_count,
            "marked_count": r.marked_count,
        }
        for r in await session.execute(stmt)
    ]


async def attendance_students(session: AsyncSession, *, teacher_id: int | None) -> list[dict]:
    """Everyone with a seat in those classes, by name, and which classes they are in."""
    s, c = students_t.c, classes_t.c
    stmt = (
        select(s.id.label("student_id"), s.first_name, s.last_name)
        .add_columns(func.array_agg(aggregate_order_by(c.id, c.period, c.id)).label("class_ids"))
        .join(enrollments_t, enrollments_t.c.student_id == s.id)
        .join(classes_t, c.id == enrollments_t.c.class_id)
        .where(enrollments_t.c.status.in_(ACTIVE_STATUSES))
        .group_by(s.id)
        .order_by(func.lower(s.last_name), func.lower(s.first_name), s.id)
    )
    if teacher_id is not None:
        stmt = stmt.where(c.teacher_id == teacher_id)
    return [dict(r) for r in (await session.execute(stmt)).mappings()]


async def attendance_sheet(session: AsyncSession, class_id: int, *, teacher_id: int | None) -> dict | None:
    """A class's current students and all their marks; None if missing or not this teacher's."""
    stmt = select(classes_t.c.id, classes_t.c.name, classes_t.c.period).where(classes_t.c.id == class_id)
    if teacher_id is not None:
        stmt = stmt.where(classes_t.c.teacher_id == teacher_id)
    cls = (await session.execute(stmt)).mappings().first()
    if cls is None:
        return None
    students = (
        (
            await session.execute(
                select(
                    students_t.c.id.label("student_id"),
                    students_t.c.first_name,
                    students_t.c.last_name,
                    enrollments_t.c.status.label("enrollment_status"),
                )
                .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
                .where(enrollments_t.c.class_id == class_id, enrollments_t.c.status.in_(ACTIVE_STATUSES))
                .order_by(students_t.c.last_name, students_t.c.first_name, students_t.c.id)
            )
        )
        .mappings()
        .all()
    )
    records = (
        (
            await session.execute(
                select(attendance_t.c.student_id, attendance_t.c.day, attendance_t.c.status, attendance_t.c.note)
                .where(
                    attendance_t.c.class_id == class_id,
                    attendance_t.c.student_id.in_([s["student_id"] for s in students]),
                )
                .order_by(attendance_t.c.day)
            )
        )
        .mappings()
        .all()
    )
    earlier = await _earlier_marks(session, cls, [s["student_id"] for s in students])
    have = {(r["student_id"], r["day"]) for r in records}
    return {
        **cls,
        "students": [dict(s) for s in students],
        "records": [dict(r) for r in records],
        "earlier": [m for m in earlier if (m["student_id"], m["day"]) not in have],
    }


async def _earlier_marks(session: AsyncSession, cls: RowMapping, students: list[int]) -> list[dict]:
    """Marks from classes these students have left: in this period, or in one where they have no class now.
    That way a student who changes class brings their attendance along."""
    a, mine, now = attendance_t.c, enrollments_t.alias("mine"), enrollments_t.alias("now")
    still_there = exists().where(
        mine.c.student_id == a.student_id, mine.c.class_id == a.class_id, mine.c.status.in_(ACTIVE_STATUSES)
    )
    has_class_then = exists().where(
        now.c.student_id == a.student_id, now.c.period == classes_t.c.period, now.c.status.in_(ACTIVE_STATUSES)
    )
    stmt = (
        select(a.student_id, a.day, a.status, classes_t.c.name.label("class_name"))
        .join(classes_t, classes_t.c.id == a.class_id)
        .where(
            a.student_id.in_(students),
            a.class_id != cls["id"],
            ~still_there,
            or_(classes_t.c.period == cls["period"], ~has_class_then),
        )
        .order_by(a.day, classes_t.c.id)
    )
    return [dict(r) for r in (await session.execute(stmt)).mappings()]


async def family_attendance(session: AsyncSession, family_id: int) -> list[dict]:
    """Each of this family's children with marks, newest day first. "Other" is staff-only."""
    rows = (
        (
            await session.execute(
                select(
                    attendance_t.c.student_id,
                    attendance_t.c.day,
                    attendance_t.c.status,
                    classes_t.c.name.label("class_name"),
                    classes_t.c.period,
                )
                .join(students_t, students_t.c.id == attendance_t.c.student_id)
                .join(classes_t, classes_t.c.id == attendance_t.c.class_id)
                .where(
                    students_t.c.family_id == family_id,
                    attendance_t.c.status.in_(FAMILY_ATTENDANCE_STATUSES),
                )
                .order_by(attendance_t.c.student_id, attendance_t.c.day.desc(), classes_t.c.period)
            )
        )
        .mappings()
        .all()
    )
    out: dict[int, dict] = {}
    for r in rows:
        child = out.setdefault(r["student_id"], {"student_id": r["student_id"], "records": []})
        child["records"].append({k: r[k] for k in ("day", "status", "class_name", "period")})
    return list(out.values())


async def attendance_report(
    session: AsyncSession, *, start: date, end: date, teacher_id: int | None, class_id: int | None = None
) -> list[dict]:
    """Classes with marks between two dates (inclusive): the days taken, and each child's marks. Current
    students with no mark are listed too; children who left the class are kept and flagged."""
    classes = await attendance_classes(session, teacher_id=teacher_id)
    if class_id is not None:
        classes = [c for c in classes if c["id"] == class_id]
    out = {
        c["id"]: {
            "name": c["name"],
            "period": c["period"],
            "teacher": c["teacher"]["label"] if c["teacher"] else None,
            "days": set(),
            "students": {},
            "notes": {},  # (day, why) -> names, for students marked Other
        }
        for c in classes
    }
    names = (students_t.c.id.label("student_id"), students_t.c.first_name, students_t.c.last_name)
    enrolled = await session.execute(
        select(enrollments_t.c.class_id, *names)
        .join(students_t, students_t.c.id == enrollments_t.c.student_id)
        .where(enrollments_t.c.class_id.in_(out), enrollments_t.c.status.in_(ACTIVE_STATUSES))
    )
    for r in enrolled:
        out[r.class_id]["students"][r.student_id] = {
            "first_name": r.first_name,
            "last_name": r.last_name,
            "left": False,
            "marks": {},
        }
    records = await session.execute(
        select(attendance_t.c.class_id, attendance_t.c.day, attendance_t.c.status, attendance_t.c.note, *names)
        .join(students_t, students_t.c.id == attendance_t.c.student_id)
        .where(attendance_t.c.class_id.in_(out), attendance_t.c.day.between(start, end))
    )
    for r in records:
        cls = out[r.class_id]
        cls["days"].add(r.day)
        student = cls["students"].setdefault(
            r.student_id, {"first_name": r.first_name, "last_name": r.last_name, "left": True, "marks": {}}
        )
        student["marks"][r.day] = r.status
        if r.note:
            cls["notes"].setdefault((r.day, r.note), []).append(f"{r.first_name} {r.last_name}")
    for cls in out.values():
        cls["days"] = sorted(cls["days"])
        cls["students"] = sorted(cls["students"].values(), key=lambda s: (s["last_name"], s["first_name"]))
    return [c for c in out.values() if c["days"]]
