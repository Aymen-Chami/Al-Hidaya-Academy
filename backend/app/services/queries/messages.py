from datetime import datetime, timedelta
from statistics import median
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models import User, classes_t, messages_t, thread_reads_t, threads_t, users_t
from app.models.enums import ADMIN_ROLES, CAN_TEACH_ROLES, Role, ThreadKind
from app.models.user import teacher_label
from app.services.engine.messages import is_participant, mark_read, teachers_of_family


async def recipients(session: AsyncSession, user: User) -> list[dict]:
    """Teachers this person may write to: every teacher for staff, their children's for a parent."""
    names = (users_t.c.id, users_t.c.first_name, users_t.c.last_name, users_t.c.display_name)
    stmt = (
        select(*names, func.string_agg(classes_t.c.name, ", ").label("classes"))
        .outerjoin(classes_t, classes_t.c.teacher_id == users_t.c.id)
        .where(users_t.c.is_active.is_(True), users_t.c.id != user.id)
        .group_by(*names)
        .order_by(users_t.c.first_name, users_t.c.last_name)
    )
    if user.role in ADMIN_ROLES:
        stmt = stmt.where(
            users_t.c.role.in_(CAN_TEACH_ROLES), or_(users_t.c.role == Role.TEACHER, classes_t.c.id.is_not(None))
        )
    else:
        stmt = stmt.where(users_t.c.id.in_(teachers_of_family(user.id)))
    return [
        {"id": r.id, "label": teacher_label(r.first_name, r.last_name, r.display_name), "classes": r.classes or ""}
        for r in await session.execute(stmt)
    ]


ANSWER_WITHIN = timedelta(days=2)


def _mine(user: User):
    own = or_(threads_t.c.starter_id == user.id, threads_t.c.teacher_id == user.id)
    return or_(own, threads_t.c.kind == ThreadKind.SCHOOL) if user.role == Role.PRINCIPAL else own


Wait = tuple[datetime, timedelta]


def response_times(messages: list[Any]) -> tuple[list[Wait], datetime | None]:
    """When each wait for an answer began and how long it took, and since when an answer is still awaited
    (None if it isn't).

    The wait starts at the first unanswered message, so writing twice doesn't restart it.
    Messages set aside as needing no answer don't start one."""
    waits, waiting_since = [], None
    for m in messages:
        if m.settled:
            continue
        if not m.is_answer:
            waiting_since = waiting_since or m.created_at
        elif waiting_since:
            waits.append((waiting_since, m.created_at - waiting_since))
            waiting_since = None
    return waits, waiting_since


async def _load(session: AsyncSession, *where: Any) -> list[dict]:
    starter, teacher = users_t.alias("starter"), users_t.alias("teacher")
    rows = await session.execute(
        select(
            threads_t,
            starter.c.first_name.label("s_first"),
            starter.c.last_name.label("s_last"),
            starter.c.role.label("s_role"),
            teacher.c.first_name.label("t_first"),
            teacher.c.last_name.label("t_last"),
            teacher.c.display_name.label("t_display"),
        )
        .join(starter, starter.c.id == threads_t.c.starter_id)
        .outerjoin(teacher, teacher.c.id == threads_t.c.teacher_id)
        .where(*where)
        .order_by(threads_t.c.last_message_at.desc(), threads_t.c.id.desc())
    )
    threads = [dict(r) for r in rows.mappings()]
    by_thread: dict[int, list] = {}
    for m in await session.execute(
        select(messages_t).where(messages_t.c.thread_id.in_([t["id"] for t in threads])).order_by(messages_t.c.id)
    ):
        by_thread.setdefault(m.thread_id, []).append(m)
    for t in threads:
        t["messages"] = by_thread.get(t["id"], [])
        t["starter"] = {"name": f"{t['s_first']} {t['s_last']}", "role": t["s_role"]}
        t["to"] = teacher_label(t["t_first"], t["t_last"], t["t_display"]) if t["teacher_id"] else "The Principal"
        t["waits"], t["waiting_since"] = response_times(t["messages"])
    return threads


async def _read_marks(session: AsyncSession, user_id: int) -> dict[int, int]:
    rows = await session.execute(
        select(thread_reads_t.c.thread_id, thread_reads_t.c.last_message_id).where(thread_reads_t.c.user_id == user_id)
    )
    return dict(rows.all())


def _summary(t: dict, read_to: int) -> dict:
    last = t["messages"][-1]
    return {
        **{k: t[k] for k in ("id", "kind", "subject", "starter", "to", "last_message_at", "waiting_since")},
        "preview": last.body[:140],
        "message_count": len(t["messages"]),
        "unread": last.id > read_to,
    }


async def my_threads(session: AsyncSession, user: User) -> list[dict]:
    read = await _read_marks(session, user.id)
    return [_summary(t, read.get(t["id"], 0)) for t in await _load(session, _mine(user))]


async def unread_count(session: AsyncSession, user: User) -> int:
    stmt = (
        select(func.count(threads_t.c.id.distinct()))
        .join(messages_t, messages_t.c.thread_id == threads_t.c.id)
        .outerjoin(
            thread_reads_t, and_(thread_reads_t.c.thread_id == threads_t.c.id, thread_reads_t.c.user_id == user.id)
        )
        .where(_mine(user), messages_t.c.id > func.coalesce(thread_reads_t.c.last_message_id, 0))
    )
    return (await session.execute(stmt)).scalar_one()


async def open_thread(session: AsyncSession, user: User, thread_id: int) -> dict | None:
    """A whole conversation. Reading it marks it read, except for a Principal looking on."""
    found = await _load(session, threads_t.c.id == thread_id)
    if not found:
        return None
    t = found[0]
    participant = is_participant(t, user.id, user.role)
    if not participant and user.role != Role.PRINCIPAL:
        return None
    if participant:
        await mark_read(session, thread_id, user.id, t["messages"][-1].id)
        await session.commit()
    names = {
        r.id: f"{r.first_name} {r.last_name}"
        for r in await session.execute(
            select(users_t.c.id, users_t.c.first_name, users_t.c.last_name).where(
                users_t.c.id.in_({m.sender_id for m in t["messages"]})
            )
        )
    }
    return {
        **_summary(t, t["messages"][-1].id),
        "can_reply": participant,
        "can_settle": participant and t["starter_id"] != user.id and t["waiting_since"] is not None,
        "messages": [
            {
                "id": m.id,
                "sender": names.get(m.sender_id, "Former member"),
                "mine": m.sender_id == user.id,
                "body": m.body,
                "created_at": m.created_at,
            }
            for m in t["messages"]
        ],
    }


def _hours(waits: list[Wait]) -> float | None:
    return round(median(w.total_seconds() for _, w in waits) / 3600, 1) if waits else None


async def answered_in_time(session: AsyncSession, since: datetime) -> dict[int, tuple[int, int]]:
    """teacher -> (answered within two days, all that were due) for what parents wrote since then. One that is
    still within its two days isn't counted yet."""
    now = clock.utcnow()
    counts: dict[int, list[int]] = {}
    for t in await _load(session, threads_t.c.kind == ThreadKind.TEACHER):
        due = [wait <= ANSWER_WITHIN for start, wait in t["waits"] if start >= since]
        if t["waiting_since"] and t["waiting_since"] >= since and now - t["waiting_since"] > ANSWER_WITHIN:
            due.append(False)
        c = counts.setdefault(t["teacher_id"], [0, 0])
        c[0] += sum(due)
        c[1] += len(due)
    return {teacher: (a, b) for teacher, (a, b) in counts.items()}


async def oversight(session: AsyncSession) -> dict:
    """For the Principal: every teacher conversation, and how quickly each teacher answers."""
    threads = await _load(session, threads_t.c.kind == ThreadKind.TEACHER)
    now = clock.utcnow()
    teachers: dict[int, dict] = {}
    for t in threads:
        s = teachers.setdefault(
            t["teacher_id"], {"id": t["teacher_id"], "label": t["to"], "conversations": 0, "waiting": [], "waits": []}
        )
        s["conversations"] += 1
        s["waits"] += t["waits"]
        if t["waiting_since"]:
            s["waiting"].append(now - t["waiting_since"])
    return {
        "teachers": sorted(
            (
                {
                    "id": s["id"],
                    "label": s["label"],
                    "conversations": s["conversations"],
                    "answers": len(s["waits"]),
                    "typical_hours": _hours(s["waits"]),
                    "waiting": len(s["waiting"]),
                    "longest_wait_hours": round(max(s["waiting"]).total_seconds() / 3600, 1) if s["waiting"] else None,
                }
                for s in teachers.values()
            ),
            key=lambda s: (-s["waiting"], s["label"]),
        ),
        "threads": [{**_summary(t, t["messages"][-1].id), "typical_hours": _hours(t["waits"])} for t in threads],
    }
