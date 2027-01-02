"""Comments, stars, points and skill levels. Staff may act on any class; a teacher only on the
classes they teach, and only for children who hold a seat there."""

from typing import Any

from sqlalchemy import Table, delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import comments_t, redemptions_t, skill_entries_t, skills_t, stars_t
from app.models.enums import ADMIN_ROLES
from app.services.engine import queries as q
from app.services.engine.tx import Actor, EngineTx

STARS_PER_POINT = 5
UNDOABLE: dict[str, Table] = {"comments": comments_t, "stars": stars_t, "redemptions": redemptions_t}


async def points_of(session: AsyncSession, student_id: int) -> dict[str, int]:
    """A child's stars and points across all their classes and years."""
    stars = (
        await session.execute(
            select(func.coalesce(func.sum(stars_t.c.stars), 0)).where(stars_t.c.student_id == student_id)
        )
    ).scalar_one()
    used = (
        await session.execute(
            select(func.coalesce(func.sum(redemptions_t.c.points), 0)).where(redemptions_t.c.student_id == student_id)
        )
    ).scalar_one()
    earned = stars // STARS_PER_POINT
    return {"stars": stars, "points_earned": earned, "points_used": used, "points_left": earned - used}


async def require_teaching(tx: EngineTx, actor: Actor, class_id: int) -> None:
    cls = await q.require_class(tx, class_id)
    if actor.role not in ADMIN_ROLES and cls["teacher_id"] != actor.id:
        raise not_found("Class")


async def _require_student_in_class(tx: EngineTx, actor: Actor, class_id: int, student_id: int) -> None:
    await require_teaching(tx, actor, class_id)
    if await q.active_in_class(tx, student_id, class_id) is None:
        raise not_found("Student")


async def _add(tx: EngineTx, actor: Actor, table: Table, action: str, student_id: int, **values: Any) -> int:
    entry_id = (
        await tx.session.execute(
            insert(table)
            .values(student_id=student_id, created_by=actor.id, created_at=clock.utcnow(), **values)
            .returning(table.c.id)
        )
    ).scalar_one()
    # Comment text stays out of the audit log: it's about a child, and the comment itself is kept.
    details = {k: v for k, v in values.items() if k not in ("body", "note")}
    tx.audit(actor, action, "student", student_id, entry_id=entry_id, **details)
    return entry_id


async def add_comment(tx: EngineTx, actor: Actor, class_id: int, student_id: int, body: str) -> int:
    await _require_student_in_class(tx, actor, class_id, student_id)
    return await _add(tx, actor, comments_t, "progress.comment", student_id, class_id=class_id, body=body)


async def give_stars(tx: EngineTx, actor: Actor, class_id: int, student_id: int, stars: int, reason: str) -> int:
    await _require_student_in_class(tx, actor, class_id, student_id)
    return await _add(tx, actor, stars_t, "progress.stars", student_id, class_id=class_id, stars=stars, reason=reason)


async def give_class_stars(
    tx: EngineTx, actor: Actor, class_id: int, student_ids: list[int], stars: int, reason: str
) -> list[int]:
    """The same stars to several children, or none of them if one isn't in the class."""
    return [await give_stars(tx, actor, class_id, sid, stars, reason) for sid in dict.fromkeys(student_ids)]


async def redeem(tx: EngineTx, actor: Actor, class_id: int, student_id: int, points: int, prize: str) -> int:
    await _require_student_in_class(tx, actor, class_id, student_id)
    left = (await points_of(tx.session, student_id))["points_left"]
    if points > left:
        have = f"{left} point{'' if left == 1 else 's'}"
        raise DomainError("NOT_ENOUGH_POINTS", f"They have {have} left, which isn't enough for this prize.")
    return await _add(
        tx, actor, redemptions_t, "progress.redeemed", student_id, class_id=class_id, points=points, prize=prize
    )


async def undo(tx: EngineTx, actor: Actor, kind: str, entry_id: int) -> None:
    """Takes back a comment, stars or a prize entered by mistake: your own, or anyone's for staff."""
    table = UNDOABLE[kind]
    row = (await tx.session.execute(select(table).where(table.c.id == entry_id))).mappings().first()
    if row is None or (actor.role not in ADMIN_ROLES and row["created_by"] != actor.id):
        raise not_found("Entry")
    await tx.session.execute(delete(table).where(table.c.id == entry_id))
    if kind == "stars" and (await points_of(tx.session, row["student_id"]))["points_left"] < 0:
        raise DomainError("POINTS_ALREADY_USED", "Points from these stars were already spent on a prize.")
    tx.audit(actor, f"progress.{kind}_undone", "student", row["student_id"], entry_id=entry_id)


async def add_skill(tx: EngineTx, actor: Actor, class_id: int, name: str) -> int:
    await require_teaching(tx, actor, class_id)
    same = select(skills_t.c.id).where(skills_t.c.class_id == class_id, func.lower(skills_t.c.name) == name.lower())
    if (await tx.session.execute(same)).first():
        raise DomainError("SKILL_EXISTS", "This class already has that on its list.")
    skill_id = (
        await tx.session.execute(insert(skills_t).values(class_id=class_id, name=name).returning(skills_t.c.id))
    ).scalar_one()
    tx.audit(actor, "progress.skill_added", "class", class_id, skill=name)
    return skill_id


async def _require_skill(tx: EngineTx, actor: Actor, skill_id: int) -> Any:
    skill = (await tx.session.execute(select(skills_t).where(skills_t.c.id == skill_id))).mappings().first()
    if skill is None:
        raise not_found("Skill")
    await require_teaching(tx, actor, skill["class_id"])
    return skill


async def remove_skill(tx: EngineTx, actor: Actor, skill_id: int) -> None:
    """Removes it with every level recorded for it."""
    skill = await _require_skill(tx, actor, skill_id)
    await tx.session.execute(delete(skills_t).where(skills_t.c.id == skill_id))
    tx.audit(actor, "progress.skill_removed", "class", skill["class_id"], skill=skill["name"])


async def set_level(tx: EngineTx, actor: Actor, skill_id: int, student_id: int, level: int, note: str | None) -> int:
    skill = await _require_skill(tx, actor, skill_id)
    await _require_student_in_class(tx, actor, skill["class_id"], student_id)
    return await _add(
        tx, actor, skill_entries_t, "progress.level", student_id, skill_id=skill_id, level=level, note=note
    )
