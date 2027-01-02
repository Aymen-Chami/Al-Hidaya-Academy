"""The Reports page's closer look: report cards, learning, attendance by class, tuition ahead, and families.

Every number comes with the names behind it, so it can be acted on."""

from collections import defaultdict
from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.school_year import Span, month_of, next_month, quarter_of, school_year_of
from app.models import (
    attendance_t,
    comments_t,
    enrollments_t,
    messages_t,
    skill_entries_t,
    skills_t,
    students_t,
    threads_t,
    users_t,
)
from app.models.enums import ACTIVE_STATUSES, Role, TuitionPlan
from app.services.engine.tuition import forecast
from app.services.queries import reports, tuition
from app.services.queries.newsletter import homework_ticks

UNCHANGED_AFTER = timedelta(days=60)
SLIPPING = 5  # percentage points under last quarter
NEW_QUARTER = timedelta(days=21)  # until then, the report cards being finished are last quarter's
MONTHS_AHEAD = 3
HOMEWORK_WEEKS = timedelta(days=28)
FEEDBACK = "Feedback: "  # as in src/views/MessagesView.jsx


def quarters_so_far() -> list[Span]:
    """This school year's quarters up to today's, oldest first."""
    today = clock.school_today()
    day, out = school_year_of(today).start, []
    while day <= today:
        out.append(quarter_of(day))
        day = next_month(out[-1].end)
    return out


def _previous() -> Span | None:
    earlier = quarters_so_far()[:-1]
    return earlier[-1] if earlier else None


def _name(r: Any) -> str:
    return f"{r.first_name} {r.last_name}"


async def _classes(session: AsyncSession) -> list[dict]:
    """Classes with anyone in them, as on the seats report: id, name, period and teacher."""
    keys = ("id", "name", "period", "teacher")
    return [{k: c[k] for k in keys} for c in await reports.seats(session) if c["students"]]


async def _students(session: AsyncSession) -> dict[int, dict[int, str]]:
    """class -> student -> name"""
    s, e = students_t.c, enrollments_t.c
    stmt = (
        select(e.class_id, s.id, s.first_name, s.last_name)
        .join(students_t, s.id == e.student_id)
        .where(e.status.in_(ACTIVE_STATUSES))
        .order_by(func.lower(s.last_name), func.lower(s.first_name), s.id)
    )
    out: dict[int, dict[int, str]] = defaultdict(dict)
    for r in await session.execute(stmt):
        out[r.class_id][r.id] = _name(r)
    return out


async def _levels(session: AsyncSession, until: datetime | None = None) -> dict[tuple[int, int], list]:
    """(skill, student) -> this school year's entries, oldest first"""
    zone = clock.school_now().tzinfo
    c = skill_entries_t.c
    start = datetime.combine(school_year_of(clock.school_today()).start, time.min, zone)
    stmt = select(c.skill_id, c.student_id, c.level, c.created_at).where(c.created_at >= start).order_by(c.id)
    if until:
        stmt = stmt.where(c.created_at < until)
    out = defaultdict(list)
    for r in await session.execute(stmt):
        out[r.skill_id, r.student_id].append(r)
    return out


async def _skills(session: AsyncSession) -> dict[int, list[tuple[int, str]]]:
    out = defaultdict(list)
    for k in await session.execute(select(skills_t).order_by(skills_t.c.id)):
        out[k.class_id].append((k.id, k.name))
    return out


async def report_cards(session: AsyncSession, number: int | None = None) -> dict:
    """For each class: whose report card for a quarter still misses levels or a comment. Levels count from
    any time this school year up to the end of the quarter; a comment has to be from the quarter itself."""
    spans = quarters_so_far()
    if number is None:
        new = len(spans) > 1 and clock.school_today() - spans[-1].start < NEW_QUARTER
        number = len(spans) - 1 if new else len(spans)
    number = min(number, len(spans))
    span = spans[number - 1]
    zone = clock.school_now().tzinfo
    start = datetime.combine(span.start, time.min, zone)
    end = datetime.combine(span.end + timedelta(days=1), time.min, zone)
    students, skills, levels = await _students(session), await _skills(session), await _levels(session, end)
    c = comments_t.c
    wrote = select(c.class_id, c.student_id).where(c.created_at >= start, c.created_at < end).distinct()
    commented = {(r.class_id, r.student_id) for r in await session.execute(wrote)}
    rows = []
    for cls in await _classes(session):
        here, asked = students[cls["id"]], skills[cls["id"]]
        no_levels = [name for sid, name in here.items() if any(not levels.get((k, sid)) for k, _ in asked)]
        rows.append(
            {
                **cls,
                "students": len(here),
                "skills": len(asked),
                "missing_levels": no_levels if asked else list(here.values()),
                "missing_comments": [name for sid, name in here.items() if (cls["id"], sid) not in commented],
            }
        )
    quarters = [{"number": n, "label": q.label} for n, q in enumerate(spans, start=1)]
    return {"number": number, "label": span.label, "quarters": quarters, "classes": rows}


async def learning(session: AsyncSession) -> list[dict]:
    """For each skill a class works on: how many students are at each level now, and who has stayed at the
    same one for two months."""
    students, skills, levels = await _students(session), await _skills(session), await _levels(session)
    before = clock.utcnow() - UNCHANGED_AFTER
    out = []
    for cls in await _classes(session):
        for skill_id, skill in skills[cls["id"]]:
            counts, unchanged, unset = [0, 0, 0, 0], [], []
            for sid, name in students[cls["id"]].items():
                entries = levels.get((skill_id, sid))
                if not entries:
                    unset.append(name)
                    continue
                now = entries[-1].level
                counts[now - 1] += 1
                since = entries[-1].created_at
                for e in reversed(entries):
                    if e.level != now:
                        break
                    since = e.created_at
                if now < 4 and since < before:
                    unchanged.append(name)
            out.append(
                {**cls, "skill_id": skill_id, "skill": skill, "counts": counts}
                | {"unset": unset, "unchanged": unchanged}
            )
    return out


async def homework(session: AsyncSession) -> list[dict]:
    """Per class, how much of the homework of the last weeks was ticked by parents, and who ticked none."""
    since = clock.school_today() - HOMEWORK_WEEKS
    by_class: dict[int, list[dict]] = defaultdict(list)
    for (class_id, _), ticks in (await homework_ticks(session, since)).items():
        by_class[class_id].append(ticks)
    out = []
    for cls in await _classes(session):
        weeks = by_class[cls["id"]]
        if weeks:
            done = [name for w in weeks for name in w["done"]]
            everyone = {name: None for w in weeks for name in (*w["done"], *w["not_yet"])}
            total = sum(len(w["done"]) + len(w["not_yet"]) for w in weeks)
            none = sorted(name for name in everyone if name not in done)
            out.append({**cls, "weeks": len(weeks), "done": len(done), "total": total, "none": none})
    return out


async def attendance(session: AsyncSession) -> dict:
    """This quarter next to last quarter, per class and per period, without "Other" marks."""
    this, last = quarter_of(clock.school_today()), _previous()
    low = (await reports.follow_up_settings(session))["low_rate_percent"]
    a = attendance_t.c
    stmt = select(a.class_id, a.student_id, a.day, a.status).where(
        a.status.in_(reports.COUNTED), a.day >= (last or this).start, a.day <= this.end
    )
    marks: dict[tuple[bool, int], list] = defaultdict(list)  # (this quarter?, class)
    for r in await session.execute(stmt):
        marks[r.day >= this.start, r.class_id].append(r)
    students = await _students(session)

    def rate(rows: list) -> int | None:
        return round(100 * sum(r.status in reports.CAME for r in rows) / len(rows)) if rows else None

    def compare(ids: list[int]) -> dict:
        now, before = ([r for i in ids for r in marks[is_now, i]] for is_now in (True, False))
        days = [len({r.day for r in rows}) for rows in (now, before)]
        rates = rate(now), rate(before)
        known = None not in rates
        slipping = known and min(days) >= reports.MIN_DAYS_FOR_RATE and rates[0] - rates[1] <= -SLIPPING
        return {"rate": rates[0], "last_rate": rates[1], "days": days[0], "slipping": slipping}

    classes, periods = [], defaultdict(list)
    for cls in await _classes(session):
        by_child = defaultdict(list)
        for r in marks[True, cls["id"]]:
            by_child[r.student_id].append(r)
        names = students[cls["id"]]
        rows = {
            names[sid]: rate(mine)
            for sid, mine in by_child.items()
            if sid in names and len(mine) >= reports.MIN_DAYS_FOR_RATE
        }
        missed = sorted((n for n, v in rows.items() if v < low), key=rows.get)
        row = {**cls, **compare([cls["id"]]), "low": [f"{n} ({rows[n]}%)" for n in missed]}
        if row["rate"] is not None or row["last_rate"] is not None:
            classes.append(row)
            periods[cls["period"]].append(cls["id"])
    return {
        "label": this.label,
        "last_label": last.label if last else None,
        "low_percent": low,
        "periods": [{"period": p, **compare(ids)} for p, ids in sorted(periods.items())],
        "classes": classes,
    }


async def tuition_ahead(session: AsyncSession) -> dict:
    """What's due this month and the next ones, and how paying has gone this school year."""
    today = clock.school_today()
    months = [month_of(today)]
    while len(months) <= MONTHS_AHEAD:
        months.append(month_of(next_month(months[-1].start)))
    year = school_year_of(today)
    charges = (await tuition.report(session, year.start, max(year.end, months[-1].end)))["charges"]
    coming, free = await forecast(session, months[-1].end)
    rows = []
    for m in months:
        made = [c for c in charges if m.start <= c["due_date"] <= m.end]
        due = made + [c for c in coming if m.start <= c["due_date"] <= m.end]
        rows.append(
            {
                "month": m.start,
                "monthly_cents": sum(c["amount_cents"] for c in due if c["plan"] == TuitionPlan.MONTHLY),
                "quarterly_cents": sum(c["amount_cents"] for c in due if c["plan"] == TuitionPlan.QUARTERLY),
                "paid_cents": sum(c["paid_cents"] for c in made),
            }
        )
    past = [c for c in charges if c["due_date"] < today and c["amount_cents"] > 0]
    return {
        "months": rows,
        "due_bills": len(past),
        "paid_on_time": sum(_on_time(c) for c in past),
        "discount_cents": sum(c["discount_cents"] for c in charges if c["due_date"] <= year.end),
        "free_children": free,
    }


def _on_time(charge: dict) -> bool:
    return (
        sum(p["amount_cents"] for p in charge["payments"] if p["paid_on"] <= charge["due_date"])
        >= charge["amount_cents"]
    )


async def families(session: AsyncSession, *, with_feedback: bool) -> dict:
    """Who isn't fully set up in the app yet, and what parents gave feedback about this school year."""
    u, s = users_t.c, students_t.c
    parents = (u.role == Role.FAMILY, u.is_active.is_(True))
    names = select(u.first_name, u.last_name, u.email).order_by(func.lower(u.last_name), func.lower(u.first_name), u.id)
    seat = select(enrollments_t.c.student_id).where(enrollments_t.c.status.in_(ACTIVE_STATUSES))
    has_child = select(s.family_id).where(s.family_id.is_not(None))
    children = select(s.first_name, s.last_name).order_by(func.lower(s.last_name), func.lower(s.first_name), s.id)

    async def people(stmt) -> list[str]:
        return [f"{_name(r)} ({r.email})" if "email" in r._fields else _name(r) for r in await session.execute(stmt)]

    return {
        "parents": (await session.execute(select(func.count()).where(*parents))).scalar_one(),
        "not_signed_up": await people(names.where(*parents, u.password_hash.is_(None))),
        "no_child": await people(names.where(*parents, u.password_hash.is_not(None), u.id.not_in(has_child))),
        "no_class": await people(
            children.join(users_t, and_(u.id == s.family_id, u.is_active.is_(True))).where(s.id.not_in(seat))
        ),
        "no_account": await people(children.where(s.family_id.is_(None), s.id.in_(seat))),
        "feedback": await _feedback(session) if with_feedback else None,
    }


async def _feedback(session: AsyncSession) -> list[dict]:
    t, m = threads_t.c, messages_t.c
    answered = select(m.id).where(m.thread_id == t.id, m.is_answer.is_(True)).exists()
    start = datetime.combine(school_year_of(clock.school_today()).start, time.min, clock.school_now().tzinfo)
    stmt = select(t.subject, answered.label("answered")).where(t.subject.startswith(FEEDBACK), t.created_at >= start)
    topics: dict[str, dict] = {}
    for r in await session.execute(stmt):
        topic = r.subject.removeprefix(FEEDBACK)
        row = topics.setdefault(topic, {"topic": topic, "count": 0, "waiting": 0})
        row["count"] += 1
        row["waiting"] += not r.answered
    return sorted(topics.values(), key=lambda x: (-x["count"], x["topic"]))
