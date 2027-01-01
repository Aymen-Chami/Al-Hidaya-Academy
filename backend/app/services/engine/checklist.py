"""The teachers' checklist after class, and finished follow-ups on Home."""

from datetime import date, timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import checklist_items_t, checklist_ticks_t, follow_ups_done_t, students_t, users_t
from app.services.engine.tx import Actor, EngineTx, first_time
from app.services.queries.community import day_off
from app.services.queries.progress import sunday_of
from app.services.queries.teaching import checklists, missing, school_days

SUNDAY = 6
AFTER_CLASS_HOUR = 14  # school ends at 1 pm
TICK_DAYS = timedelta(days=14)


async def add_item(tx: EngineTx, actor: Actor, name: str) -> int:
    c = checklist_items_t
    values = {"name": name, "since": clock.school_today()}
    item_id = (await tx.session.execute(insert(c).values(**values).returning(c.c.id))).scalar_one()
    tx.audit(actor, "checklist.item_added", "checklist_item", item_id, name=name)
    return item_id


async def remove_item(tx: EngineTx, actor: Actor, item_id: int) -> None:
    c = checklist_items_t
    gone = (await tx.session.execute(delete(c).where(c.c.id == item_id).returning(c.c.name))).scalar_one_or_none()
    if gone is None:
        raise not_found("Checklist item")
    tx.audit(actor, "checklist.item_removed", "checklist_item", item_id, name=gone)


async def tick(tx: EngineTx, actor: Actor, item_id: int, day: date, done: bool) -> None:
    today = clock.school_today()
    if sunday_of(day) != day or not today - TICK_DAYS <= day <= today:
        raise DomainError("INVALID_DAY", "Choose a Sunday from the last two weeks.", status_code=422)
    if (await tx.session.execute(select(checklist_items_t).where(checklist_items_t.c.id == item_id))).first() is None:
        raise not_found("Checklist item")
    k, key = checklist_ticks_t, {"item_id": item_id, "teacher_id": actor.id, "day": day}
    if done:
        await tx.session.execute(pg_insert(k).values(**key).on_conflict_do_nothing())
    else:
        await tx.session.execute(delete(k).filter_by(**key))


async def remind_after_class(tx: EngineTx) -> int:
    """On Sunday afternoon, one email to each teacher who taught, with what's still open: their hours first,
    then the rest of the checklist. Nothing goes out when it's all done or school was closed."""
    now = clock.school_now()
    day = now.date()
    if now.weekday() != SUNDAY or now.hour < AFTER_CLASS_HOUR or await day_off(tx.session, day):
        return 0
    if day not in await school_days(tx.session, 1):
        return 0
    rows = {r["teacher_id"]: r for r in await checklists(tx.session, [day])}
    u, sent = users_t.c, 0
    for t in await tx.session.execute(select(u.id, u.email, u.first_name).where(u.id.in_(rows), u.is_active.is_(True))):
        row = rows[t.id]
        left = missing(row)
        if not left or not await first_time(tx, f"after-class:{day}:{t.id}"):
            continue
        hours = any(i["key"] == "hours" and not i["done"] for i in row["general"])
        if hours:
            left.remove("Record your hours")
        tx.email(t.email, "after_class", first_name=t.first_name, day=f"{day:%B} {day.day}", hours=hours, left=left)
        sent += 1
    return sent


async def finish_follow_up(tx: EngineTx, actor: Actor, student_id: int, note: str | None) -> None:
    if (await tx.session.execute(select(students_t.c.id).where(students_t.c.id == student_id))).first() is None:
        raise not_found("Student")
    values = {"day": clock.school_today(), "note": note, "done_by": actor.id, "done_at": clock.utcnow()}
    stmt = pg_insert(follow_ups_done_t).values(student_id=student_id, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["student_id"], set_=values))
    tx.audit(actor, "follow_up.done", "student", student_id)  # the note stays out: it's about a child


async def reopen_follow_up(tx: EngineTx, actor: Actor, student_id: int) -> None:
    await tx.session.execute(delete(follow_ups_done_t).where(follow_ups_done_t.c.student_id == student_id))
    tx.audit(actor, "follow_up.reopened", "student", student_id)
