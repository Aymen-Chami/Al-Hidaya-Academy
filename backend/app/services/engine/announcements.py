"""Announcements: Management and the Principal write to the school, teachers to their own classes.

Posting emails everyone it's for, once. Correcting or removing one changes only what the app shows.
"""

from sqlalchemy import delete, insert, select, update

from app.core import clock
from app.core.errors import forbidden, not_found
from app.models import announcements_t, classes_t, users_t
from app.models.enums import ADMIN_ROLES, Audience
from app.models.user import teacher_label
from app.services.engine.progress import require_teaching
from app.services.engine.tx import Actor, EngineTx
from app.services.queries.school import in_audience, in_class


async def post(
    tx: EngineTx, actor: Actor, *, title: str, body: str, audience: Audience | None, class_id: int | None
) -> int:
    """To an audience (staff only), or to the families of one class (staff, or the teacher who teaches it)."""
    if class_id is not None:
        await require_teaching(tx, actor, class_id)
        audience, who = Audience.FAMILIES, in_class(class_id)
    elif actor.role in ADMIN_ROLES and audience is not None:
        who = in_audience(audience)
    else:
        raise forbidden("Teachers can write to the families of their own classes only.")

    values = {"title": title, "body": body, "audience": audience, "class_id": class_id, "author_id": actor.id}
    stmt = insert(announcements_t).values(**values, created_at=clock.utcnow()).returning(announcements_t.c.id)
    announcement_id = (await tx.session.execute(stmt)).scalar_one()

    params = {"title": title, "body": body}
    if class_id is not None:
        author = (await tx.session.execute(select(users_t).where(users_t.c.id == actor.id))).one()
        class_name = select(classes_t.c.name).where(classes_t.c.id == class_id)
        params["class_name"] = (await tx.session.execute(class_name)).scalar_one()
        params["sender"] = teacher_label(author.first_name, author.last_name, author.display_name)
    emails = (await tx.session.execute(select(users_t.c.email).where(who))).scalars().all()
    for email in emails:
        tx.email(email, "announcement", **params)
    tx.audit(
        actor,
        "announcement.posted",
        "announcement",
        announcement_id,
        audience=audience.value,
        class_id=class_id,
        emailed=len(emails),
    )
    return announcement_id


async def _require_own(tx: EngineTx, actor: Actor, announcement_id: int) -> dict:
    """Management and the Principal may change any; a teacher only what they posted."""
    stmt = select(announcements_t).where(announcements_t.c.id == announcement_id)
    row = (await tx.session.execute(stmt)).mappings().first()
    if row is None or (actor.role not in ADMIN_ROLES and row["author_id"] != actor.id):
        raise not_found("Announcement")
    return dict(row)


async def edit(tx: EngineTx, actor: Actor, announcement_id: int, *, title: str, body: str) -> None:
    old = await _require_own(tx, actor, announcement_id)
    if (old["title"], old["body"]) == (title, body):
        return
    stmt = update(announcements_t).where(announcements_t.c.id == announcement_id)
    await tx.session.execute(stmt.values(title=title, body=body, updated_at=clock.utcnow()))
    before = {"title": old["title"], "body": old["body"]}
    tx.audit(actor, "announcement.edited", "announcement", announcement_id, before=before)


async def remove(tx: EngineTx, actor: Actor, announcement_id: int) -> None:
    old = await _require_own(tx, actor, announcement_id)
    await tx.session.execute(delete(announcements_t).where(announcements_t.c.id == announcement_id))
    before = {"title": old["title"], "body": old["body"]}
    tx.audit(actor, "announcement.removed", "announcement", announcement_id, before=before)
