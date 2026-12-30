"""Teachers' hours and what the Principal pays for them. Only that teacher and the Principal see them.

The app keeps the record; it doesn't pay anyone or work out taxes."""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, forbidden, not_found
from app.core.school_year import month_of
from app.models import teacher_pay_t, time_entries_t, timesheet_access_t, users_t
from app.models.enums import Role
from app.services.engine.tx import Actor, EngineTx

OLDEST = timedelta(days=366)


async def _require_teacher(tx: EngineTx, teacher_id: int) -> Any:
    stmt = select(users_t).where(users_t.c.id == teacher_id, users_t.c.role == Role.TEACHER)
    teacher = (await tx.session.execute(stmt)).first()
    if teacher is None:
        raise not_found("Teacher")
    return teacher


async def set_access(tx: EngineTx, actor: Actor, teacher_id: int, enabled: bool) -> None:
    await _require_teacher(tx, teacher_id)
    a = timesheet_access_t
    if enabled:
        await tx.session.execute(pg_insert(a).values(teacher_id=teacher_id).on_conflict_do_nothing())
    else:
        await tx.session.execute(delete(a).where(a.c.teacher_id == teacher_id))
    tx.audit(actor, "timesheet.access", "user", teacher_id, enabled=enabled)


async def _require_open(tx: EngineTx, teacher_id: int, day: date) -> None:
    p = teacher_pay_t
    closed = select(p.c.month).where(p.c.teacher_id == teacher_id, p.c.month == day.replace(day=1))
    if (await tx.session.execute(closed)).first():
        raise DomainError(
            "MONTH_CLOSED", f"The Principal already entered the payment for {day:%B}. Message them to change the hours."
        )


async def _own_entry(tx: EngineTx, actor: Actor, entry_id: int) -> Any:
    t = time_entries_t
    entry = (await tx.session.execute(select(t).where(t.c.id == entry_id, t.c.teacher_id == actor.id))).first()
    if entry is None:
        raise not_found("Entry")
    await _require_open(tx, actor.id, entry.day)
    return entry


async def _require_access(tx: EngineTx, actor: Actor) -> None:
    stmt = select(timesheet_access_t).where(timesheet_access_t.c.teacher_id == actor.id)
    if (await tx.session.execute(stmt)).first() is None:
        raise forbidden("The Principal hasn't turned on hours for your account.")


async def save_entry(tx: EngineTx, actor: Actor, entry_id: int | None, values: dict[str, Any]) -> int:
    """Adds an entry, or changes one (entry_id)."""
    await _require_access(tx, actor)
    if entry_id is not None:
        await _own_entry(tx, actor, entry_id)
    today, day = clock.school_today(), values["day"]
    if not today - OLDEST <= day <= today:
        raise DomainError("INVALID_DAY", "Choose today or a day in the past year.", status_code=422)
    await _require_open(tx, actor.id, day)
    t = time_entries_t
    others = select(func.coalesce(func.sum(t.c.minutes), 0)).where(t.c.teacher_id == actor.id, t.c.day == day)
    if entry_id is not None:
        others = others.where(t.c.id != entry_id)
    if (await tx.session.execute(others)).scalar_one() + values["minutes"] > 24 * 60:
        raise DomainError("TOO_MANY_HOURS", "That's more than 24 hours in one day.")
    values = {**values, "updated_at": clock.utcnow()}
    if entry_id is None:
        stmt = insert(t).values(teacher_id=actor.id, **values).returning(t.c.id)
        entry_id = (await tx.session.execute(stmt)).scalar_one()
    else:
        await tx.session.execute(update(t).where(t.c.id == entry_id).values(**values))
    tx.audit(actor, "timesheet.entry_saved", "time_entry", entry_id, day=day.isoformat(), minutes=values["minutes"])
    return entry_id


async def remove_entry(tx: EngineTx, actor: Actor, entry_id: int) -> None:
    entry = await _own_entry(tx, actor, entry_id)
    await tx.session.execute(delete(time_entries_t).where(time_entries_t.c.id == entry_id))
    before = {"day": entry.day.isoformat(), "minutes": entry.minutes}
    tx.audit(actor, "timesheet.entry_removed", "time_entry", entry_id, **before)


async def _require_paid_person(tx: EngineTx, user_id: int) -> Any:
    """A teacher, or someone who has since changed role but still has hours to be paid for."""
    has_hours = select(time_entries_t.c.id).where(time_entries_t.c.teacher_id == user_id).exists()
    stmt = select(users_t).where(users_t.c.id == user_id, (users_t.c.role == Role.TEACHER) | has_hours)
    person = (await tx.session.execute(stmt)).first()
    if person is None:
        raise not_found("Teacher")
    return person


async def set_pay(tx: EngineTx, actor: Actor, teacher_id: int, month: date, values: dict[str, Any]) -> None:
    """Enters or changes the payment for a month and closes its hours. `minutes` is what the Principal
    was looking at, so an amount is never saved for hours that changed meanwhile."""
    teacher = await _require_paid_person(tx, teacher_id)
    span = month_of(month)
    if span.start > clock.school_today():
        raise DomainError("FUTURE_DATE", "That month hasn't started.", status_code=422)
    t = time_entries_t
    total = select(func.coalesce(func.sum(t.c.minutes), 0)).where(
        t.c.teacher_id == teacher_id, t.c.day.between(span.start, span.end)
    )
    if (await tx.session.execute(total)).scalar_one() != values["minutes"]:
        raise DomainError("HOURS_CHANGED", "The teacher changed their hours just now. Check them again.")
    p = teacher_pay_t
    stmt = select(p.c.amount_cents, p.c.paid_on).where(p.c.teacher_id == teacher_id, p.c.month == span.start)
    before = (await tx.session.execute(stmt)).first()
    values = {**values, "updated_at": clock.utcnow()}
    stmt = pg_insert(p).values(teacher_id=teacher_id, month=span.start, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["teacher_id", "month"], set_=values))
    if before is None or tuple(before) != (values["amount_cents"], values["paid_on"]):
        what = "updated" if before else "entered"
        tx.email(teacher.email, "pay_entered", first_name=teacher.first_name, month=span.label, what=what)
    tx.audit(actor, "timesheet.pay_saved", "user", teacher_id, month=span.label, amount_cents=values["amount_cents"])


async def remove_pay(tx: EngineTx, actor: Actor, teacher_id: int, month: date) -> None:
    """Takes the payment back, so the teacher can change that month's hours again."""
    p, start = teacher_pay_t, month.replace(day=1)
    stmt = delete(p).where(p.c.teacher_id == teacher_id, p.c.month == start).returning(p.c.amount_cents)
    gone = (await tx.session.execute(stmt)).first()
    if gone is None:
        raise not_found("Payment")
    tx.audit(actor, "timesheet.pay_removed", "user", teacher_id, month=f"{start:%B %Y}", amount_cents=gone.amount_cents)
