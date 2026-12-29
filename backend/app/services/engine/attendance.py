"""Attendance marks. Staff may mark any class; a teacher only the classes they teach."""

from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import attendance_t, enrollments_t
from app.models.enums import ACTIVE_STATUSES, ADMIN_ROLES, AttendanceStatus
from app.services.engine import queries as q
from app.services.engine.tx import Actor, EngineTx


async def save_marks(
    tx: EngineTx, actor: Actor, class_id: int, day: date, marks: dict[int, AttendanceStatus | None]
) -> None:
    """Sets (or, with None, clears) the mark of each given student. All or nothing."""
    cls = await q.require_class(tx, class_id)
    if actor.role not in ADMIN_ROLES and cls["teacher_id"] != actor.id:
        raise not_found("Class")
    # One day of slack: the school's "today" can be ahead of UTC.
    if day > clock.utcnow().date() + timedelta(days=1):
        raise DomainError("FUTURE_DATE", "Attendance can't be taken for a future date.", status_code=422)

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
                set_={k: stmt.excluded[k] for k in ("status", "marked_by", "updated_at")},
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
