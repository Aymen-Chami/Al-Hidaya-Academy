"""The Principal's numbers: who to follow up with on Home, and the Reports page."""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.school_year import next_month, quarter_of, school_year_of
from app.models import (
    attendance_t,
    classes_t,
    enrollment_changes_t,
    enrollments_t,
    follow_up_settings_t,
    safety_t,
    students_t,
    users_t,
)
from app.models.enums import ACTIVE_STATUSES, AttendanceStatus
from app.services.queries import messages, tuition
from app.services.queries.common import seat_counts, teacher_ref, waitlist_counts
from app.services.queries.newsletter import newsletter_status

COUNTED = (AttendanceStatus.ON_TIME, AttendanceStatus.TARDY, AttendanceStatus.ABSENT)
CAME = (AttendanceStatus.ON_TIME, AttendanceStatus.TARDY)
MIN_DAYS_FOR_RATE = 3  # one absence in one Sunday isn't a pattern
USUAL_DAYS = 8
RECENT_DAYS = 4
NEWSLETTER_GRACE = timedelta(days=3)  # written by Wednesday
LATE_AFTER = timedelta(days=30)


async def follow_up_settings(session: AsyncSession) -> dict:
    row = (await session.execute(select(follow_up_settings_t))).mappings().first()
    return dict(row) if row else {"absences_in_row": 3, "low_rate_percent": 70}


def _enrolled():
    return select(enrollments_t.c.student_id).where(enrollments_t.c.status.in_(ACTIVE_STATUSES))


async def _children(session: AsyncSession, *where) -> dict[int, dict]:
    stmt = (
        select(
            students_t.c.id.label("student_id"),
            students_t.c.first_name,
            students_t.c.last_name,
            users_t.c.first_name.label("p_first"),
            users_t.c.last_name.label("p_last"),
            users_t.c.phone,
            users_t.c.email,
        )
        .outerjoin(users_t, users_t.c.id == students_t.c.family_id)
        .where(students_t.c.id.in_(_enrolled()), *where)
        .order_by(students_t.c.last_name, students_t.c.first_name)
    )
    return {
        r["student_id"]: {**r, "parent": f"{r['p_first']} {r['p_last']}" if r["p_first"] else None}
        for r in (await session.execute(stmt)).mappings()
    }


async def _days_by_child(session: AsyncSession) -> dict[int, dict[date, bool]]:
    """child -> day -> did they come to any class? This school year; "Other" marks are left out."""
    stmt = (
        select(
            attendance_t.c.student_id,
            attendance_t.c.day,
            func.bool_or(attendance_t.c.status.in_(CAME)).label("came"),
        )
        .where(attendance_t.c.status.in_(COUNTED), attendance_t.c.day >= school_year_of(clock.school_today()).start)
        .group_by(attendance_t.c.student_id, attendance_t.c.day)
        .order_by(attendance_t.c.day)
    )
    out: dict[int, dict[date, bool]] = defaultdict(dict)
    for r in await session.execute(stmt):
        out[r.student_id][r.day] = r.came
    return out


async def follow_up(session: AsyncSession) -> list[dict]:
    """Children who missed several school days in a row, or whose attendance this quarter is low."""
    s = await follow_up_settings(session)
    children, days = await _children(session), await _days_by_child(session)
    quarter = quarter_of(clock.school_today()).start
    out = []
    for sid, child in children.items():
        streak = 0
        for came in reversed(days[sid].values()):
            if came:
                break
            streak += 1
        recent = [came for day, came in days[sid].items() if day >= quarter]
        rate = round(100 * sum(recent) / len(recent)) if len(recent) >= MIN_DAYS_FOR_RATE else None
        if streak >= s["absences_in_row"] or (rate is not None and rate < s["low_rate_percent"]):
            out.append({**child, "absences_in_row": streak, "rate": rate})
    return sorted(out, key=lambda c: (-c["absences_in_row"], c["rate"] if c["rate"] is not None else 100))


async def latest_day(session: AsyncSession) -> dict | None:
    """The last school day: how many children came, and how many usually do."""
    came: dict[date, list[bool]] = defaultdict(list)
    for by_day in (await _days_by_child(session)).values():
        for day, value in by_day.items():
            came[day].append(value)
    if not came:
        return None
    *before, last = sorted(came)
    before = before[-USUAL_DAYS:]
    return {
        "day": last,
        "came": sum(came[last]),
        "expected": len(came[last]),
        "usual": round(sum(sum(came[d]) for d in before) / len(before)) if before else None,
    }


async def missing_safety(session: AsyncSession) -> list[dict]:
    has_contact = select(safety_t.c.student_id)
    return list((await _children(session, students_t.c.id.not_in(has_contact))).values())


async def quarter_tuition(session: AsyncSession) -> dict:
    today = clock.school_today()
    span = quarter_of(today)
    charges = (await tuition.report(session, date(2000, 1, 1), date(2100, 1, 1)))["charges"]
    this = [c for c in charges if span.start <= c["due_date"] <= span.end]
    due = [c for c in charges if c["due_date"] <= today and c["balance_cents"] > 0]
    late = [c for c in due if c["due_date"] < today - LATE_AFTER]
    names = {c["family"]["id"]: f"{c['family']['first_name']} {c['family']['last_name']}" for c in late}
    return {
        "label": span.label,
        "billed_cents": sum(c["amount_cents"] for c in this),
        "paid_cents": sum(c["paid_cents"] for c in this),
        "owed_cents": sum(c["balance_cents"] for c in due),
        "late_cents": sum(c["balance_cents"] for c in late),
        "late_families": sorted(names.values()),
    }


# ---------------------------------------------------------------- the Reports page


def _class_columns():
    return (
        classes_t.c.id,
        classes_t.c.name,
        classes_t.c.period,
        classes_t.c.capacity,
        classes_t.c.teacher_id,
        users_t.c.first_name,
        users_t.c.last_name,
        users_t.c.display_name,
    )


def _label(r) -> str | None:
    ref = teacher_ref(r["teacher_id"], r["first_name"], r["last_name"], r["display_name"])
    return ref["label"] if ref else None


async def seats(session: AsyncSession) -> list[dict]:
    taken, waiting = seat_counts(), waitlist_counts()
    stmt = (
        select(
            *_class_columns(),
            func.coalesce(taken.c.n, 0).label("students"),
            func.coalesce(waiting.c.n, 0).label("waitlist"),
        )
        .outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
        .outerjoin(taken, taken.c.class_id == classes_t.c.id)
        .outerjoin(waiting, waiting.c.class_id == classes_t.c.id)
        .order_by(classes_t.c.period, classes_t.c.sort_order, classes_t.c.id)
    )
    return [{**r, "teacher": _label(r)} for r in (await session.execute(stmt)).mappings()]


async def late_arrivals(session: AsyncSession) -> list[dict]:
    """This quarter: tardy marks out of all marks (without "Other"), for classes that have any."""
    a = attendance_t
    stmt = (
        select(
            *_class_columns(),
            func.count(case((a.c.status == AttendanceStatus.TARDY, 1))).label("tardy"),
            func.count().label("marks"),
        )
        .join(a, a.c.class_id == classes_t.c.id)
        .outerjoin(users_t, users_t.c.id == classes_t.c.teacher_id)
        .where(a.c.status.in_(COUNTED), a.c.day >= quarter_of(clock.school_today()).start)
        .group_by(classes_t.c.id, users_t.c.id)
    )
    rows = [{**r, "teacher": _label(r)} for r in (await session.execute(stmt)).mappings()]
    return sorted(rows, key=lambda r: -r["tardy"] / r["marks"])


async def teacher_work(session: AsyncSession) -> list[dict]:
    """The last school days: attendance taken, newsletters written, and parents answered."""
    today = clock.school_today()
    open_days = (
        select(attendance_t.c.day)
        .where(attendance_t.c.status.in_(COUNTED), attendance_t.c.day <= today)
        .group_by(attendance_t.c.day)
        .order_by(attendance_t.c.day.desc())
        .limit(RECENT_DAYS)
    )
    days = (await session.execute(open_days)).scalars().all()
    marked = await session.execute(
        select(attendance_t.c.class_id, attendance_t.c.day).where(attendance_t.c.day.in_(days)).distinct()
    )
    taken = {(r.class_id, r.day) for r in marked}
    work: dict[int, dict] = {}
    for c in await seats(session):
        if c["teacher_id"] and c["students"]:
            w = work.setdefault(c["teacher_id"], {"id": c["teacher_id"], "name": c["teacher"], "classes": []})
            w["classes"].append(c["id"])
    news: dict[int, list[bool]] = defaultdict(list)  # class -> written?, for the days it was due
    for day in days:
        if day <= today - NEWSLETTER_GRACE:
            for n in await newsletter_status(session, day, teacher_id=None):
                if n["covered"] is not None or n["missing"]:
                    news[n["id"]].append(n["covered"] is not None)
    replies = {t["id"]: t for t in (await messages.oversight(session))["teachers"]}
    out = []
    for w in work.values():
        written = [x for c in w["classes"] for x in news[c]]
        out.append(
            {
                "id": w["id"],
                "name": w["name"],
                "attendance_done": sum((c, d) in taken for c in w["classes"] for d in days),
                "attendance_due": len(w["classes"]) * len(days),
                "newsletters_done": sum(written),
                "newsletters_due": len(written),
                "typical_hours": replies.get(w["id"], {}).get("typical_hours"),
                "waiting": replies.get(w["id"], {}).get("waiting", 0),
            }
        )
    return sorted(out, key=lambda t: t["name"].lower())  # by name: this isn't a ranking


async def enrollment_by_month(session: AsyncSession) -> list[dict]:
    """This school year so far: children who joined and left each month, and how many were here at its
    end, next to the same month a year before (once there's a year to compare)."""
    today = clock.school_today()
    log = enrollment_changes_t
    rows = (await session.execute(select(log.c.day, log.c.joined, log.c.counted).order_by(log.c.day))).all()
    if not rows:
        return []

    def total_before(day: date) -> int | None:
        seen = [1 if r.joined else -1 for r in rows if r.day < day]
        return sum(seen) if seen else None

    out = []
    month = school_year_of(today).start
    while month <= today:
        after = next_month(month)
        total = total_before(after)
        if total is not None:
            changes = [r for r in rows if r.counted and month <= r.day < after]
            out.append(
                {
                    "month": month,
                    "joined": sum(r.joined for r in changes),
                    "left": sum(not r.joined for r in changes),
                    "total": total,
                    "last_year": total_before(date(after.year - 1, after.month, 1)),
                }
            )
        month = after
    return out
