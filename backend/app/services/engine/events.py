"""Event sign-up sheets: staff open them, any account can take a line until its spots run out."""

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.config import get_settings
from app.core.errors import DomainError, not_found
from app.models import event_sheets_t, sheet_items_t, sheet_signups_t, users_t
from app.models.enums import Audience
from app.services.engine import announcements
from app.services.engine.tx import Actor, EngineTx, first_time

REMIND_FROM_HOUR = 9


def _long(day) -> str:
    return f"{day:%A, %B} {day.day}"


async def create(tx: EngineTx, actor: Actor, values: dict[str, Any]) -> int:
    fields = {k: values[k] for k in ("title", "details", "day")}
    stmt = insert(event_sheets_t).values(**fields, created_at=clock.utcnow()).returning(event_sheets_t.c.id)
    sheet_id = (await tx.session.execute(stmt)).scalar_one()
    await _add_items(tx, sheet_id, list(enumerate(values["items"])))
    tx.audit(actor, "event.opened", "event_sheet", sheet_id, title=values["title"])
    if values.get("announce"):
        needs = "\n".join(f"- {i['name']}" for i in values["items"])
        body = f"{_long(values['day'])}\n\n{values['details']}\n\nWe need:\n{needs}".replace("\n\n\n\n", "\n\n")
        body += f"\n\nSign up here: {get_settings().app_base_url}/#/events"
        title = f"Sign up: {values['title']}"[:120]
        await announcements.post(tx, actor, title=title, body=body, audience=Audience.FAMILIES, class_id=None)
    return sheet_id


async def _add_items(tx: EngineTx, sheet_id: int, items: list[tuple[int, dict]]) -> None:
    rows = [
        {"sheet_id": sheet_id, "position": n, "kind": i["kind"], "name": i["name"], "spots": i["spots"]}
        for n, i in items
    ]
    if rows:
        await tx.session.execute(insert(sheet_items_t).values(rows))


async def _require_sheet(tx: EngineTx, sheet_id: int) -> Any:
    sheet = (await tx.session.execute(select(event_sheets_t).where(event_sheets_t.c.id == sheet_id))).first()
    if sheet is None:
        raise not_found("Event")
    return sheet


async def edit(tx: EngineTx, actor: Actor, sheet_id: int, values: dict[str, Any]) -> None:
    """Saves the event and its lines. A line people signed up for can't be removed or made too small."""
    await _require_sheet(tx, sheet_id)
    taken = func.count(sheet_signups_t.c.user_id)
    rows = await tx.session.execute(
        select(sheet_items_t.c.id, sheet_items_t.c.name, taken.label("taken"))
        .outerjoin(sheet_signups_t, sheet_signups_t.c.item_id == sheet_items_t.c.id)
        .where(sheet_items_t.c.sheet_id == sheet_id)
        .group_by(sheet_items_t.c.id)
    )
    existing = {r.id: r for r in rows}
    kept = {i["id"]: (n, i) for n, i in enumerate(values["items"]) if i["id"] is not None}
    if not kept.keys() <= existing.keys():
        raise not_found("Line")
    for item_id, old in existing.items():
        spots = kept[item_id][1]["spots"] if item_id in kept else 0
        if spots < old.taken:
            people = "1 person has" if old.taken == 1 else f"{old.taken} people have"
            raise DomainError("SPOTS_TAKEN", f"{people} already signed up for “{old.name}”. Message them first.")
    gone = existing.keys() - kept.keys()
    if gone:
        await tx.session.execute(delete(sheet_items_t).where(sheet_items_t.c.id.in_(gone)))
    for item_id, (n, i) in kept.items():
        line = {"position": n, "kind": i["kind"], "name": i["name"], "spots": i["spots"]}
        await tx.session.execute(update(sheet_items_t).where(sheet_items_t.c.id == item_id).values(**line))
    await _add_items(tx, sheet_id, [(n, i) for n, i in enumerate(values["items"]) if i["id"] is None])
    fields = {k: values[k] for k in ("title", "details", "day")}
    await tx.session.execute(update(event_sheets_t).where(event_sheets_t.c.id == sheet_id).values(**fields))
    tx.audit(actor, "event.edited", "event_sheet", sheet_id)


async def _helpers(tx: EngineTx, *where: Any) -> list[Any]:
    """Active people signed up, one row per line they took."""
    stmt = (
        select(
            event_sheets_t.c.id.label("sheet_id"),
            event_sheets_t.c.title,
            event_sheets_t.c.day,
            sheet_items_t.c.name,
            sheet_signups_t.c.note,
            users_t.c.id.label("user_id"),
            users_t.c.email,
            users_t.c.first_name,
        )
        .join(sheet_items_t, sheet_items_t.c.sheet_id == event_sheets_t.c.id)
        .join(sheet_signups_t, sheet_signups_t.c.item_id == sheet_items_t.c.id)
        .join(users_t, users_t.c.id == sheet_signups_t.c.user_id)
        .where(users_t.c.is_active.is_(True), *where)
        .order_by(event_sheets_t.c.id, users_t.c.id, sheet_items_t.c.position)
    )
    return list(await tx.session.execute(stmt))


async def remove(tx: EngineTx, actor: Actor, sheet_id: int) -> None:
    """Removes the sheet, and tells everyone who had signed up if it hasn't happened yet."""
    sheet = await _require_sheet(tx, sheet_id)
    if sheet.day >= clock.school_today():
        helpers = {h.user_id: h for h in await _helpers(tx, event_sheets_t.c.id == sheet_id)}
        for h in helpers.values():
            tx.email(h.email, "event_cancelled", first_name=h.first_name, title=sheet.title, day=_long(sheet.day))
    await tx.session.execute(delete(event_sheets_t).where(event_sheets_t.c.id == sheet_id))
    tx.audit(actor, "event.removed", "event_sheet", sheet_id, title=sheet.title)


async def sign_up(tx: EngineTx, actor: Actor, item_id: int, note: str) -> None:
    """Takes a spot; signing up again changes the note. The engine lock keeps two people from taking
    the last spot at the same moment."""
    item = (
        await tx.session.execute(
            select(sheet_items_t.c.spots, event_sheets_t.c.day)
            .join(event_sheets_t, event_sheets_t.c.id == sheet_items_t.c.sheet_id)
            .where(sheet_items_t.c.id == item_id)
        )
    ).first()
    if item is None:
        raise not_found("Line")
    if item.day < clock.school_today():
        raise DomainError("DAY_PASSED", "That day has passed.")
    taken = await tx.session.execute(select(sheet_signups_t.c.user_id).where(sheet_signups_t.c.item_id == item_id))
    people = set(taken.scalars())
    if actor.id not in people and len(people) >= item.spots:
        raise DomainError("SPOTS_FULL", "Thank you, but someone has just taken the last spot.")
    stmt = pg_insert(sheet_signups_t).values(item_id=item_id, user_id=actor.id, note=note, created_at=clock.utcnow())
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["item_id", "user_id"], set_={"note": note}))


async def step_back(tx: EngineTx, actor: Actor, item_id: int) -> None:
    s = sheet_signups_t
    await tx.session.execute(delete(s).where(s.c.item_id == item_id, s.c.user_id == actor.id))


async def remind_helpers(tx: EngineTx) -> None:
    """The morning before an event, one email to each person with everything they signed up for."""
    now = clock.school_now()
    if now.hour < REMIND_FROM_HOUR:
        return
    mine: dict[tuple[int, int], list[Any]] = {}
    for h in await _helpers(tx, event_sheets_t.c.day == now.date() + timedelta(days=1)):
        mine.setdefault((h.sheet_id, h.user_id), []).append(h)
    for (sheet_id, user_id), rows in mine.items():
        h = rows[0]
        if await first_time(tx, f"event:{sheet_id}:{h.day}:{user_id}"):
            items = [f"{r.name}: {r.note}" if r.note else r.name for r in rows]
            tx.email(h.email, "event_reminder", first_name=h.first_name, title=h.title, day=_long(h.day), items=items)
