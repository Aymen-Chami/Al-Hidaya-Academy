"""Conversations with a teacher or with the school (the Principal).

A teacher conversation belongs to the person who started it and the teacher; the Principal can read
it but isn't part of it. A school question belongs to its sender and whoever is Principal."""

from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError, not_found
from app.models import classes_t, enrollments_t, messages_t, students_t, thread_reads_t, threads_t, users_t
from app.models.enums import ACTIVE_STATUSES, ADMIN_ROLES, CAN_TEACH_ROLES, Role, ThreadKind
from app.services.engine.tx import Actor, EngineTx


def teachers_of_family(family_id: int):
    """Teachers of the classes this family's children hold a seat in."""
    return (
        select(classes_t.c.teacher_id)
        .join(enrollments_t, enrollments_t.c.class_id == classes_t.c.id)
        .join(students_t, students_t.c.id == enrollments_t.c.student_id)
        .where(
            students_t.c.family_id == family_id,
            enrollments_t.c.status.in_(ACTIVE_STATUSES),
            classes_t.c.teacher_id.is_not(None),
            classes_t.c.teacher_id != family_id,
        )
    )


async def start_thread(
    tx: EngineTx, actor: Actor, *, kind: ThreadKind, teacher_id: int | None, subject: str, body: str
) -> int:
    if kind == ThreadKind.TEACHER:
        allowed = select(users_t.c.id).where(
            users_t.c.id == teacher_id,
            users_t.c.id != actor.id,
            users_t.c.is_active.is_(True),
            users_t.c.role.in_(CAN_TEACH_ROLES),
        )
        if actor.role not in ADMIN_ROLES:
            allowed = allowed.where(users_t.c.id.in_(teachers_of_family(actor.id)))
        if (await tx.session.execute(allowed)).first() is None:
            raise DomainError(
                "NOT_YOUR_TEACHER", "You can message the teachers of your children's classes.", status_code=422
            )
    else:
        teacher_id = None
        if actor.is_principal:
            raise DomainError(
                "OWN_QUESTION", "These questions come to you. Message a teacher instead.", status_code=422
            )
    now = clock.utcnow()
    thread_id = (
        await tx.session.execute(
            insert(threads_t)
            .values(
                kind=kind,
                subject=subject,
                starter_id=actor.id,
                teacher_id=teacher_id,
                created_at=now,
                last_message_at=now,
            )
            .returning(threads_t.c.id)
        )
    ).scalar_one()
    await _post(tx, actor, thread_id, kind, actor.id, teacher_id, subject, body)
    tx.audit(actor, "message.started", "thread", thread_id, kind=kind.value, teacher_id=teacher_id)
    return thread_id


async def reply(tx: EngineTx, actor: Actor, thread_id: int, body: str) -> None:
    t = (await tx.session.execute(select(threads_t).where(threads_t.c.id == thread_id))).mappings().first()
    if t is None or not is_participant(t, actor.id, actor.role):
        raise not_found("Conversation")
    await _post(tx, actor, thread_id, t["kind"], t["starter_id"], t["teacher_id"], t["subject"], body)


async def settle(tx: EngineTx, actor: Actor, thread_id: int) -> None:
    """The teacher (or the Principal, on a school question) says the last messages need no answer."""
    t = (await tx.session.execute(select(threads_t).where(threads_t.c.id == thread_id))).mappings().first()
    if t is None or not is_participant(t, actor.id, actor.role) or actor.id == t["starter_id"]:
        raise not_found("Conversation")
    m = messages_t.c
    last_answer = select(func.max(m.id)).where(m.thread_id == thread_id, m.is_answer).scalar_subquery()
    await tx.session.execute(
        update(messages_t)
        .where(m.thread_id == thread_id, m.is_answer.is_(False), m.id > func.coalesce(last_answer, 0))
        .values(settled=True)
    )
    tx.audit(actor, "message.settled", "thread", thread_id)


def is_participant(thread: Any, user_id: int, role: Role) -> bool:
    if user_id in (thread["starter_id"], thread["teacher_id"]):
        return True
    return thread["kind"] == ThreadKind.SCHOOL and role == Role.PRINCIPAL


async def _post(
    tx: EngineTx,
    actor: Actor,
    thread_id: int,
    kind: ThreadKind,
    starter_id: int,
    teacher_id: int | None,
    subject: str,
    body: str,
) -> None:
    now = clock.utcnow()
    from_starter = actor.id == starter_id
    message_id = (
        await tx.session.execute(
            insert(messages_t)
            .values(thread_id=thread_id, sender_id=actor.id, is_answer=not from_starter, body=body, created_at=now)
            .returning(messages_t.c.id)
        )
    ).scalar_one()
    await tx.session.execute(update(threads_t).where(threads_t.c.id == thread_id).values(last_message_at=now))
    await mark_read(tx.session, thread_id, actor.id, message_id)

    if not from_starter:
        to = users_t.c.id == starter_id
    elif kind == ThreadKind.TEACHER:
        to = users_t.c.id == teacher_id
    else:
        to = users_t.c.role == Role.PRINCIPAL
    sender = (
        await tx.session.execute(select(users_t.c.first_name, users_t.c.last_name).where(users_t.c.id == actor.id))
    ).one()
    for r in await tx.session.execute(select(users_t.c.email).where(to, users_t.c.is_active.is_(True))):
        tx.email(r.email, "new_message", sender=f"{sender.first_name} {sender.last_name}", subject=subject, body=body)


async def mark_read(session, thread_id: int, user_id: int, message_id: int) -> None:
    stmt = pg_insert(thread_reads_t).values(thread_id=thread_id, user_id=user_id, last_message_id=message_id)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["thread_id", "user_id"],
            set_={"last_message_id": message_id},
            where=thread_reads_t.c.last_message_id < message_id,
        )
    )
