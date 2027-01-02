"""What parents do on their Home page: home stars and thanks. And the value the Principal sets for a week."""

from datetime import date

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import home_stars_t, students_t, teacher_thanks_t, value_weeks_t
from app.models.enums import StarReason
from app.services.engine.tx import Actor, EngineTx
from app.services.queries.home import teachers_of
from app.services.queries.progress import sunday_of


async def set_home_star(tx: EngineTx, actor: Actor, student_id: int, value: StarReason, given: bool) -> None:
    """Gives (or takes back) today's home star for one value."""
    s, h = students_t.c, home_stars_t
    if (await tx.session.execute(select(s.id).where(s.id == student_id, s.family_id == actor.id))).first() is None:
        raise not_found("Student")
    key = {"student_id": student_id, "day": clock.school_today(), "value": value}
    if given:
        await tx.session.execute(pg_insert(h).values(**key).on_conflict_do_nothing())
    else:
        await tx.session.execute(delete(h).filter_by(**key))


async def thank(tx: EngineTx, actor: Actor, teacher_id: int) -> None:
    if teacher_id not in await teachers_of(tx.session, actor.id):
        raise not_found("Teacher")
    row = {"teacher_id": teacher_id, "family_id": actor.id, "sunday": sunday_of(clock.school_today())}
    stmt = pg_insert(teacher_thanks_t).values(**row, created_at=clock.utcnow())
    await tx.session.execute(stmt.on_conflict_do_nothing())


async def set_value(tx: EngineTx, actor: Actor, sunday: date, value: StarReason | None, note: str | None) -> None:
    if sunday_of(sunday) != sunday:
        raise DomainError("INVALID_WEEK", "Choose a Sunday.", status_code=422)
    values = {"value": value, "note": note}
    stmt = pg_insert(value_weeks_t).values(sunday=sunday, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["sunday"], set_=values))
    tx.audit(actor, "value_week.saved", "value_week", None, sunday=sunday.isoformat(), value=value and value.value)
