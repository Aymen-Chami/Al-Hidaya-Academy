"""What teachers do around a class: the checklist for a Sunday, and how they keep up over the last ones.

Most of the checklist ticks itself from what's in the app. Teachers tick only what the app can't see."""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models import (
    attendance_t,
    audit_t,
    checklist_items_t,
    checklist_ticks_t,
    classes_t,
    comments_t,
    enrollments_t,
    newsletters_t,
    skill_entries_t,
    skills_t,
    stars_t,
    time_entries_t,
    timesheet_access_t,
)
from app.models.enums import ACTIVE_STATUSES, AttendanceStatus
from app.services.queries import messages
from app.services.queries.community import day_off, published_at
from app.services.queries.reports import COUNTED, seats

RECENT_DAYS = 4
NEWSLETTER_DUE = timedelta(days=1)  # by the end of Monday
WEEK = timedelta(days=7)
CLASS_ITEMS = {
    "attendance": "Take attendance",
    "stars": "Give stars for our values",
    "progress": "Set a level or write a comment",
    "newsletter": "Write the newsletter",
}


def _at(day: date) -> datetime:
    return datetime.combine(day, time.min, clock.school_now().tzinfo)


async def _seats_on(session: AsyncSession, classes: list[int]) -> dict[int, dict[int, date]]:
    """class -> student -> the day they got their seat"""
    e, zone = enrollments_t.c, clock.school_now().tzinfo
    stmt = select(e.class_id, e.student_id, e.created_at).where(e.class_id.in_(classes), e.status.in_(ACTIVE_STATUSES))
    out: dict[int, dict[int, date]] = defaultdict(dict)
    for r in await session.execute(stmt):
        out[r.class_id][r.student_id] = r.created_at.astimezone(zone).date()
    return out


async def _touched(session: AsyncSession, start: date, end: date) -> tuple[list[Any], list[Any]]:
    """(class, student, day) of every star, and of every level or comment, between two days."""
    since, until, zone = _at(start), _at(end + timedelta(days=1)), clock.school_now().tzinfo

    async def rows(class_id, table) -> list[tuple[int, int, date]]:
        c = table.c
        stmt = select(class_id, c.student_id, c.created_at).where(c.created_at >= since, c.created_at < until)
        if table is skill_entries_t:
            stmt = stmt.join(skills_t, skills_t.c.id == c.skill_id)
        return [(a, b, at.astimezone(zone).date()) for a, b, at in await session.execute(stmt) if a]

    progress = await rows(skills_t.c.class_id, skill_entries_t) + await rows(comments_t.c.class_id, comments_t)
    return await rows(stars_t.c.class_id, stars_t), progress


async def checklists(session: AsyncSession, days: list[date], *, teacher_id: int | None = None) -> list[dict]:
    """For each teacher and day: their classes that met with what's done, and what's asked once a day."""
    classes = [
        c for c in await seats(session) if c["teacher_id"] and c["students"] and teacher_id in (None, c["teacher_id"])
    ]
    if not classes or not days:
        return []
    ids = [c["id"] for c in classes]
    enrolled = await _seats_on(session, ids)
    a = attendance_t.c
    marks: dict[tuple[int, date], dict[int, str]] = defaultdict(dict)
    for r in await session.execute(select(a.class_id, a.student_id, a.day, a.status).where(a.day.in_(days))):
        marks[r.class_id, r.day][r.student_id] = r.status
    stars, progress = await _touched(session, min(days), max(days) + WEEK)
    n = newsletters_t.c
    stmt = select(n.class_id, n.sunday).where(n.sunday.in_(days))
    written = {(r.class_id, r.sunday) for r in await session.execute(stmt)}
    paid = set((await session.execute(select(timesheet_access_t.c.teacher_id))).scalars())
    t = time_entries_t.c
    hours = {(r.teacher_id, r.day) for r in await session.execute(select(t.teacher_id, t.day).where(t.day.in_(days)))}
    items = (await session.execute(select(checklist_items_t).order_by(checklist_items_t.c.id))).all()
    k = checklist_ticks_t.c
    stmt = select(checklist_ticks_t).where(k.day.in_(days))
    ticks = {(r.item_id, r.teacher_id, r.day) for r in await session.execute(stmt)}

    def within(rows: list, class_id: int, day: date) -> bool:
        return any(c == class_id and day <= d < day + WEEK for c, _, d in rows)

    out: dict[tuple[int, date], dict] = {}
    for c in classes:
        for day in days:
            here = marks[c["id"], day]
            if here and all(s == AttendanceStatus.OTHER for s in here.values()):
                continue  # the class didn't meet
            unmarked = [sid for sid, since in enrolled[c["id"]].items() if since <= day and sid not in here]
            done = {
                "attendance": bool(here) and not unmarked,
                "stars": within(stars, c["id"], day),
                "progress": within(progress, c["id"], day),
                "newsletter": (c["id"], day) in written,
            }
            teacher = c["teacher_id"]
            who = {"teacher_id": teacher, "teacher": c["teacher"]}
            row = out.setdefault((teacher, day), {**who, "day": day, "classes": []})
            row["classes"].append(
                {
                    "id": c["id"],
                    "name": c["name"],
                    "period": c["period"],
                    "items": [{"key": key, "label": label, "done": done[key]} for key, label in CLASS_ITEMS.items()],
                }
            )
    for (teacher, day), row in out.items():
        row["general"] = [
            {"id": i.id, "key": "own", "label": i.name, "done": (i.id, teacher, day) in ticks}
            for i in items
            if i.since <= day
        ]
        if teacher in paid:
            entered = {"id": None, "key": "hours", "label": "Record your hours", "done": (teacher, day) in hours}
            row["general"].insert(0, entered)
    return list(out.values())


def missing(row: dict) -> list[str]:
    """What's left, in words."""
    return [f"{c['name']}: {i['label'].lower()}" for c in row["classes"] for i in c["items"] if not i["done"]] + [
        i["label"] for i in row["general"] if not i["done"]
    ]


async def my_checklist(session: AsyncSession, teacher_id: int, day: date) -> dict:
    off = await day_off(session, day)
    rows = [] if off else await checklists(session, [day], teacher_id=teacher_id)
    row = rows[0] if rows else {"classes": [], "general": []}
    return {"day": day, "off": off, "classes": row["classes"], "general": row["general"]}


async def school_days(session: AsyncSession, limit: int = RECENT_DAYS) -> list[date]:
    """The latest days the school was open, newest first."""
    a = attendance_t.c
    stmt = select(a.day).where(a.status.in_(COUNTED), a.day <= clock.school_today()).group_by(a.day)
    return list((await session.execute(stmt.order_by(a.day.desc()).limit(limit))).scalars())


async def _taken_same_day(session: AsyncSession, days: list[date]) -> set[tuple[int, date]]:
    """(class, day) whose marks were all entered on the day itself. Correcting one later is fine, and so are
    absences that parents reported, which the app marks by itself."""
    a, log, zone = attendance_t.c, audit_t.c, clock.school_now().tzinfo
    first: dict[tuple[int, str, str], date] = {}
    stmt = select(log.entity_id, log.details, log.created_at).where(
        log.action == "attendance.saved", log.created_at >= _at(min(days)), log.entity_id.is_not(None)
    )
    for r in await session.execute(stmt.order_by(log.id)):
        for student, status in r.details["marks"].items():
            if status:
                first.setdefault((r.entity_id, r.details["day"], student), r.created_at.astimezone(zone).date())
    marked: dict[tuple[int, date], bool] = {}
    for r in await session.execute(select(a.class_id, a.day, a.student_id).where(a.day.in_(days))):
        key = (r.class_id, r.day)
        entered = first.get((r.class_id, r.day.isoformat(), str(r.student_id)), r.day)
        marked[key] = marked.get(key, True) and entered <= r.day
    return {key for key, in_time in marked.items() if in_time}


async def teacher_work(session: AsyncSession) -> list[dict]:
    """How each teacher kept up over the last school days. The score is the average of six shares: classes with
    attendance fully taken on the day, students given stars for the values, students with a level or comment,
    newsletters written in time, parents answered within two days, and what else is on the checklist. A share
    with nothing due is left out, and nothing counts twice."""
    today, days = clock.school_today(), await school_days(session)
    rows: dict[int, list[dict]] = defaultdict(list)
    for r in await checklists(session, days):
        rows[r["teacher_id"]].append(r)
    classes: dict[int, dict] = {}
    for c in await seats(session):
        if c["teacher_id"] and c["students"]:
            w = classes.setdefault(c["teacher_id"], {"name": c["teacher"], "ids": []})
            w["ids"].append(c["id"])
    enrolled = await _seats_on(session, [i for w in classes.values() for i in w["ids"]])
    stars, progress = await _touched(session, min(days), today) if days else ([], [])
    starred, updated = {(c, s) for c, s, _ in stars}, {(c, s) for c, s, _ in progress}
    n = newsletters_t.c
    stmt = select(n.class_id, n.sunday, n.created_at).where(n.sunday.in_(days))
    # In time: before families get it. Staff filling in for a teacher isn't the teacher being in time.
    in_time = {
        (r.class_id, r.sunday)
        for r in await session.execute(stmt.add_columns(n.author_id, classes_t.c.teacher_id).join(classes_t))
        if r.created_at < published_at(r.sunday) and r.author_id in (None, r.teacher_id)
    }
    same_day = await _taken_same_day(session, days) if days else set()
    answered = await messages.answered_in_time(session, _at(min(days))) if days else {}
    replies = {t["id"]: t for t in (await messages.oversight(session))["teachers"]}
    out = []
    for teacher, w in classes.items():
        met = [(r["day"], c["id"], c["items"][0]["done"]) for r in rows[teacher] for c in r["classes"]]
        taken = [done and (c, day) in same_day for day, c, done in met]
        # Today isn't over: what's missing isn't late yet.
        taken = [ok for ok, (day, _, _) in zip(taken, met, strict=True) if ok or day < today]
        over = [r for r in rows[teacher] if r["day"] + NEWSLETTER_DUE < today]
        boxes = [i["done"] for r in over for i in r["general"]]
        children = [(c, sid) for c in w["ids"] for sid in enrolled[c]]
        news = [(c, day) in in_time for day, c, _ in met if (c, day) in in_time or clock.utcnow() >= published_at(day)]
        replied, asked = answered.get(teacher, (0, 0))
        row = {
            "id": teacher,
            "name": w["name"],
            "attendance_done": sum(taken),
            "attendance_due": len(taken),
            "students": len(children) if days else 0,
            "starred": sum(x in starred for x in children),
            "updated": sum(x in updated for x in children),
            "checklist_done": sum(boxes),
            "checklist_due": len(boxes),
            "newsletters_done": sum(news),
            "newsletters_due": len(news),
            "answers_done": replied,
            "answers_due": asked,
            "typical_hours": replies.get(teacher, {}).get("typical_hours"),
            "waiting": replies.get(teacher, {}).get("waiting", 0),
            "left": missing(rows[teacher][0]) if rows[teacher] else [],
        }
        shares = [
            done / due
            for done, due in (
                (row["attendance_done"], row["attendance_due"]),
                (row["starred"], row["students"]),
                (row["updated"], row["students"]),
                (row["newsletters_done"], row["newsletters_due"]),
                (row["answers_done"], row["answers_due"]),
                (row["checklist_done"], row["checklist_due"]),
            )
            if due
        ]
        out.append({**row, "score": round(100 * sum(shares) / len(shares)) if met and shares else None})
    return sorted(out, key=lambda t: t["name"].lower())
