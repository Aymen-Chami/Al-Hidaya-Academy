"""Absences parents report ahead of time."""

from datetime import date, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import absence_reports_t, attendance_t, enrollments_t
from app.models.enums import ACTIVE_STATUSES, AttendanceStatus
from app.services.engine import queries as q
from app.services.engine.tx import Actor, EngineTx
from app.services.queries.community import covers_day_off, day_off

DAYS_AHEAD = 180


async def report(tx: EngineTx, actor: Actor, student_id: int, day: date, note: str) -> None:
    """Tells the child's teachers they won't come. Reporting the same day again changes the reason."""
    await q.require_student(tx, student_id, actor=actor)
    today = clock.school_today()
    if not today <= day <= today + timedelta(days=DAYS_AHEAD):
        raise DomainError("INVALID_DAY", "Choose today or a day in the next few months.", status_code=422)
    if off := await day_off(tx.session, day):
        raise DomainError("NO_CLASS", f"There's no class that day ({off}).", status_code=422)
    values = {"note": note, "reported_by": actor.id, "applied_at": None, "created_at": clock.utcnow()}
    stmt = pg_insert(absence_reports_t).values(student_id=student_id, day=day, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["student_id", "day"], set_=values))
    tx.audit(actor, "absence.reported", "student", student_id, day=day.isoformat())
    await apply_reports(tx)


async def cancel(tx: EngineTx, actor: Actor, report_id: int) -> None:
    r = (await tx.session.execute(select(absence_reports_t).where(absence_reports_t.c.id == report_id))).first()
    if r is None:
        raise not_found("Absence")
    await q.require_student(tx, r.student_id, actor=actor)
    if r.applied_at is not None:
        raise DomainError("ALREADY_MARKED", "The teacher already has this. Please send them a message instead.")
    await tx.session.execute(delete(absence_reports_t).where(absence_reports_t.c.id == report_id))
    tx.audit(actor, "absence.cancelled", "student", r.student_id, day=r.day.isoformat())


async def apply_reports(tx: EngineTx) -> None:
    """On the day, marks the child Other with the parent's reason in every class, unless the teacher has
    marked them already. Done once, so a teacher can change or clear the mark. Days off are left alone."""
    now, today = clock.utcnow(), clock.school_today()
    due = (
        await tx.session.execute(
            select(absence_reports_t).where(
                absence_reports_t.c.day <= today,
                absence_reports_t.c.applied_at.is_(None),
                ~covers_day_off(absence_reports_t.c.day),
            )
        )
    ).all()
    for r in due:
        classes = await tx.session.execute(
            select(enrollments_t.c.class_id).where(
                enrollments_t.c.student_id == r.student_id, enrollments_t.c.status.in_(ACTIVE_STATUSES)
            )
        )
        rows = [
            {
                "student_id": r.student_id,
                "class_id": class_id,
                "day": r.day,
                "status": AttendanceStatus.OTHER,
                "note": r.note,
                "marked_by": r.reported_by,
                "updated_at": now,
            }
            for class_id in classes.scalars()
        ]
        if rows:
            await tx.session.execute(pg_insert(attendance_t).values(rows).on_conflict_do_nothing())
    if due:
        ids = [r.id for r in due]
        await tx.session.execute(
            update(absence_reports_t).where(absence_reports_t.c.id.in_(ids)).values(applied_at=now)
        )
