"""The weekly newsletter: what each class covered on Sunday. Teachers write it by Tuesday."""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError
from app.models import newsletters_t, reminders_sent_t, users_t
from app.services.engine.progress import require_teaching
from app.services.engine.tx import Actor, EngineTx
from app.services.queries.newsletter import newsletter_status

TUESDAY = 1
REMIND_FROM_HOUR = 9


def last_sunday(today: date) -> date:
    return today - timedelta(days=(today.weekday() + 1) % 7)


async def save_newsletter(
    tx: EngineTx, actor: Actor, class_id: int, sunday: date, covered: str, homework: str | None
) -> None:
    await require_teaching(tx, actor, class_id)
    if last_sunday(sunday) != sunday or sunday > clock.school_today() + timedelta(days=7):
        raise DomainError("INVALID_WEEK", "Choose a Sunday, no later than the coming one.", status_code=422)
    now = clock.utcnow()
    values = {"covered": covered, "homework": homework, "author_id": actor.id, "updated_at": now}
    stmt = pg_insert(newsletters_t).values(class_id=class_id, sunday=sunday, created_at=now, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["class_id", "sunday"], set_=values))
    tx.audit(actor, "newsletter.saved", "class", class_id, sunday=sunday.isoformat())


async def remind_teachers(tx: EngineTx) -> int:
    """On Tuesday morning, one email to each teacher who still owes a newsletter for last Sunday.
    Runs through Wednesday in case the server was down; nobody gets it twice."""
    now = clock.school_now()
    if now.weekday() not in (TUESDAY, TUESDAY + 1) or (now.weekday() == TUESDAY and now.hour < REMIND_FROM_HOUR):
        return 0
    sunday = last_sunday(now.date())
    missing: dict[int, list[str]] = {}
    for c in await newsletter_status(tx.session, sunday, teacher_id=None):
        if c["missing"]:
            missing.setdefault(c["teacher"]["id"], []).append(c["name"])
    sent = 0
    for t in await tx.session.execute(
        select(users_t.c.id, users_t.c.email, users_t.c.first_name).where(
            users_t.c.id.in_(missing), users_t.c.is_active.is_(True)
        )
    ):
        key = f"newsletter:{sunday}:{t.id}"
        first_time = await tx.session.execute(
            pg_insert(reminders_sent_t)
            .values(key=key, created_at=clock.utcnow())
            .on_conflict_do_nothing()
            .returning(reminders_sent_t.c.key)
        )
        if first_time.first() is None:
            continue
        tx.email(
            t.email,
            "newsletter_reminder",
            first_name=t.first_name,
            sunday=f"{sunday:%B} {sunday.day}",
            classes=missing[t.id],
        )
        sent += 1
    return sent
