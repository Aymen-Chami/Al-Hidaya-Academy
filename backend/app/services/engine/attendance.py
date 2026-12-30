"""Attendance marks. Staff may mark any class; a teacher only the classes they teach."""

from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import attendance_t, classes_t, enrollments_t, students_t, users_t
from app.models.enums import ACTIVE_STATUSES, ADMIN_ROLES, AttendanceStatus
from app.services.engine import queries as q
from app.services.engine.tx import Actor, EngineTx, first_time
from app.services.queries.community import day_off

ALERT_AFTER = timedelta(minutes=15)


def absence_key(student_id: int, day: date) -> str:
    return f"absent:{day}:{student_id}"


async def save_marks(
    tx: EngineTx,
    actor: Actor,
    class_id: int,
    day: date,
    marks: dict[int, AttendanceStatus | None],
    notes: dict[int, str] | None = None,
) -> None:
    """Sets (or, with None, clears) the mark of each given student. All or nothing. `notes` say why a
    student is marked Other; saving without one removes it. Notes stay out of the audit log."""
    cls = await q.require_class(tx, class_id)
    if actor.role not in ADMIN_ROLES and cls["teacher_id"] != actor.id:
        raise not_found("Class")
    # One day of slack: the school's "today" can be ahead of UTC.
    if day > clock.utcnow().date() + timedelta(days=1):
        raise DomainError("FUTURE_DATE", "Attendance can't be taken for a future date.", status_code=422)

    if any(marks.values()) and (off := await day_off(tx.session, day)):  # clearing a mark is still fine
        raise DomainError(
            "NO_CLASS", f'The calendar says there\'s no class on {day:%B} {day.day} ("{off}").', status_code=422
        )

    enrolled = set(
        (
            await tx.session.execute(
                select(enrollments_t.c.student_id).where(
                    enrollments_t.c.class_id == class_id, enrollments_t.c.status.in_(ACTIVE_STATUSES)
                )
            )
        ).scalars()
    )
    if not marks.keys() <= enrolled:
        raise DomainError("NOT_IN_CLASS", "That student isn't in this class any more. Refresh and try again.")

    cleared = [sid for sid, status in marks.items() if status is None]
    if cleared:
        await tx.session.execute(
            delete(attendance_t).where(
                attendance_t.c.class_id == class_id, attendance_t.c.day == day, attendance_t.c.student_id.in_(cleared)
            )
        )
    now = clock.utcnow()
    rows = [
        {
            "student_id": sid,
            "class_id": class_id,
            "day": day,
            "status": status,
            "note": (notes or {}).get(sid),
            "marked_by": actor.id,
            "updated_at": now,
        }
        for sid, status in marks.items()
        if status is not None
    ]
    if rows:
        stmt = pg_insert(attendance_t).values(rows)
        await tx.session.execute(
            stmt.on_conflict_do_update(
                index_elements=["student_id", "class_id", "day"],
                set_={k: stmt.excluded[k] for k in ("status", "note", "marked_by", "updated_at")},
            )
        )
    tx.audit(
        actor,
        "attendance.saved",
        "class",
        class_id,
        day=day.isoformat(),
        marks={str(sid): status.value if status else None for sid, status in marks.items()},
    )


async def close_days(tx: EngineTx, actor: Actor, first: date, last: date, *, clear_marks: bool) -> None:
    """Before days become "No class": they can't keep attendance, or reports would count children as absent
    when there was no school. Marks are only removed once someone has agreed to it."""
    days = attendance_t.c.day.between(first, last)
    stmt = select(attendance_t.c.day, func.count().label("n")).where(days).group_by(attendance_t.c.day)
    taken = (await tx.session.execute(stmt.order_by(attendance_t.c.day))).all()
    if not taken:
        return
    if not clear_marks:
        raise DomainError(
            "MARKS_EXIST",
            f"Attendance was already taken on {', '.join(f'{t.day:%B} {t.day.day}' for t in taken)}.",
            details={"marks": sum(t.n for t in taken), "days": [t.day.isoformat() for t in taken]},
        )
    await tx.session.execute(delete(attendance_t).where(days))
    tx.audit(actor, "attendance.cleared", "calendar", None, days={t.day.isoformat(): t.n for t in taken})


async def send_absence_alerts(tx: EngineTx) -> int:
    """Emails a parent the day their child is marked absent: once per child and day, one email per
    family. Waits a little after the last change, so a slip of the finger can be put right first."""
    now = clock.utcnow()
    today = clock.school_today()
    rows = await tx.session.execute(
        select(
            attendance_t.c.student_id,
            attendance_t.c.day,
            students_t.c.first_name.label("child"),
            students_t.c.last_name.label("child_last"),
            classes_t.c.name,
            users_t.c.id.label("family_id"),
            users_t.c.email,
            users_t.c.first_name,
        )
        .join(students_t, students_t.c.id == attendance_t.c.student_id)
        .join(users_t, users_t.c.id == students_t.c.family_id)
        .join(classes_t, classes_t.c.id == attendance_t.c.class_id)
        .where(
            attendance_t.c.status == AttendanceStatus.ABSENT,
            attendance_t.c.day == today,
            attendance_t.c.updated_at <= now - ALERT_AFTER,
            users_t.c.is_active.is_(True),
        )
        .order_by(users_t.c.id, students_t.c.id, classes_t.c.period)
    )
    families: dict[int, dict] = {}
    for r in rows:
        family = families.setdefault(r.family_id, {"email": r.email, "first_name": r.first_name, "children": {}})
        child = family["children"].setdefault(r.student_id, {"student": f"{r.child} {r.child_last}", "classes": []})
        child["classes"].append(r.name)
    sent = 0
    for family in families.values():
        children = [c for sid, c in family["children"].items() if await first_time(tx, absence_key(sid, today))]
        if children:
            tx.email(
                family["email"],
                "absence_alert",
                first_name=family["first_name"],
                day=f"{today:%A, %B} {today.day}",
                children=children,
            )
            sent += 1
    return sent
