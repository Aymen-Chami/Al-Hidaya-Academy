"""Who owes what, who paid, and each family's own statement."""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.school_year import quarter_of
from app.models import (
    charges_t,
    enrollments_t,
    family_parents_t,
    family_plans_t,
    payment_notices_t,
    payments_t,
    receipt_addresses_t,
    student_plans_t,
    students_t,
    tuition_settings_t,
    users_t,
)
from app.models.enums import EnrollmentStatus, TuitionPlan

# A child's plan, when joined to both tables. None = monthly.
child_plan = func.coalesce(student_plans_t.c.plan, family_plans_t.c.plan).label("plan")


async def settings(session: AsyncSession) -> dict | None:
    row = (await session.execute(select(tuition_settings_t))).mappings().first()
    return dict(row) if row else None


def charge_status(amount: int, paid: int, due: date, today: date) -> str:
    if amount == 0:
        return "waived"
    if paid >= amount:
        return "paid"
    if due < today:
        return "overdue"
    return "partial" if paid else "due"


async def _charges(session: AsyncSession, *where: Any) -> list[dict]:
    today = clock.school_today()
    charges = (
        (await session.execute(select(charges_t).where(*where).order_by(charges_t.c.period_start.desc())))
        .mappings()
        .all()
    )
    payments: dict[int, list[dict]] = {}
    for p in (
        await session.execute(
            select(payments_t)
            .where(payments_t.c.charge_id.in_([c["id"] for c in charges]))
            .order_by(payments_t.c.paid_on, payments_t.c.id)
        )
    ).mappings():
        payments.setdefault(p["charge_id"], []).append(dict(p))
    stmt = select(payment_notices_t).where(payment_notices_t.c.charge_id.in_([c["id"] for c in charges]))
    notices = {n["charge_id"]: dict(n) for n in (await session.execute(stmt)).mappings()}
    names = await _names(session, charges)
    out = []
    for c in charges:
        mine = payments.get(c["id"], [])
        paid = sum(p["amount_cents"] for p in mine)
        out.append(
            {
                **c,
                "child_names": names[c["id"]],
                "discount_cents": max((c["full_cents"] or 0) - c["amount_cents"], 0) if not c["locked"] else 0,
                "payments": mine,
                "notice": notices.get(c["id"]),
                "paid_cents": paid,
                "balance_cents": c["amount_cents"] - paid,
                "status": charge_status(c["amount_cents"], paid, c["due_date"], today),
            }
        )
    return out


async def _names(session: AsyncSession, charges: list) -> dict[int, str | None]:
    """Who each charge is for. Those billed before the names were kept show the family's children, if the
    number fits."""
    kids: dict[int, list[str]] = {}
    if old := {c["family_id"] for c in charges if c["child_names"] is None}:
        s = students_t.c
        stmt = select(s.family_id, s.first_name, s.last_name).where(s.family_id.in_(old)).order_by(s.id)
        for k in await session.execute(stmt):
            kids.setdefault(k.family_id, []).append(f"{k.first_name} {k.last_name}")
    out = {}
    for c in charges:
        mine = kids.get(c["family_id"], [])
        out[c["id"]] = c["child_names"] or (", ".join(mine) if mine and len(mine) == c["children"] else None)
    return out


async def family_charges(session: AsyncSession, family_id: int) -> list[dict]:
    return await _charges(session, charges_t.c.family_id == family_id)


async def report(session: AsyncSession, start: date, end: date) -> dict:
    """Every family billed for any part of start..end, with what they paid. A quarterly charge shows
    in each of its months, in full."""
    charges = await _with_families(
        session, await _charges(session, charges_t.c.period_start <= end, charges_t.c.period_end >= start)
    )
    # Payments parents reported for any other period, so they aren't missed while looking at this one.
    here = {c["id"] for c in charges}
    said = select(payment_notices_t.c.charge_id)
    others = await _charges(session, charges_t.c.id.in_(said), charges_t.c.id.not_in(here))
    by_method: dict[str, int] = {}
    for c in charges:
        for p in c["payments"]:
            by_method[p["method"]] = by_method.get(p["method"], 0) + p["amount_cents"]
    return {
        "charges": charges,
        "reported_elsewhere": await _with_families(session, others),
        "billed_cents": sum(c["amount_cents"] for c in charges),
        "paid_cents": sum(c["paid_cents"] for c in charges),
        "balance_cents": sum(c["balance_cents"] for c in charges),
        "by_method": by_method,
    }


async def _with_families(session: AsyncSession, charges: list[dict]) -> list[dict]:
    """The charges with whose they are, in alphabetical order."""
    people = {
        u.id: u
        for u in await session.execute(
            select(
                users_t.c.id,
                users_t.c.first_name,
                users_t.c.last_name,
                users_t.c.email,
                users_t.c.phone,
                family_parents_t.c.father,
                family_parents_t.c.mother,
            )
            .outerjoin(family_parents_t, family_parents_t.c.family_id == users_t.c.id)
            .where(users_t.c.id.in_({c["family_id"] for c in charges}))
        )
    }
    for c in charges:
        u = people[c["family_id"]]
        c["family"] = {
            "id": u.id,
            "first_name": u.first_name,
            "last_name": u.last_name,
            "email": u.email,
            "phone": u.phone,
            "father": u.father or None,
            "mother": u.mother or None,
        }
    charges.sort(key=lambda c: (c["family"]["last_name"].lower(), c["family"]["first_name"].lower(), c["period_start"]))
    return charges


async def open_notices(session: AsyncSession) -> int:
    return (await session.execute(select(func.count()).select_from(payment_notices_t))).scalar_one()


async def family_payments(session: AsyncSession, family_id: int) -> list[dict]:
    """Every payment this family made, oldest first, with the bill it was for and which children that covers."""
    settled = (
        select(payments_t.c.charge_id, func.sum(payments_t.c.amount_cents).label("paid_cents"))
        .group_by(payments_t.c.charge_id)
        .subquery("settled")
    )
    c = charges_t.c
    stmt = (
        select(payments_t, c.label, c.period_start, c.period_end, c.children, c.child_names)
        .add_columns(c.amount_cents.label("billed_cents"), settled.c.paid_cents)
        .join(charges_t, c.id == payments_t.c.charge_id)
        .join(settled, settled.c.charge_id == c.id)
        .where(c.family_id == family_id)
        .order_by(payments_t.c.paid_on, payments_t.c.id)
    )
    rows = [dict(r) for r in (await session.execute(stmt)).mappings()]
    names = await _names(session, [{**r, "family_id": family_id} for r in rows])
    for r in rows:
        r["child_names"] = names[r["id"]]
    return rows


async def receipt_address(session: AsyncSession, user_id: int) -> str:
    a = receipt_addresses_t
    return (await session.execute(select(a.c.address).where(a.c.user_id == user_id))).scalar_one_or_none() or ""


async def overdue_families(session: AsyncSession) -> int:
    """How many families have an unpaid charge past its due date."""
    charges = await _charges(session, charges_t.c.due_date < clock.school_today())
    return len({c["family_id"] for c in charges if c["status"] == "overdue"})


async def families(session: AsyncSession) -> dict:
    """Every family with an approved child, and how each child is paid for."""
    s, u, p = students_t.c, users_t.c, family_parents_t.c
    here = select(enrollments_t.c.student_id).where(enrollments_t.c.status == EnrollmentStatus.APPROVED)
    rows = await session.execute(
        select(s.id, s.first_name, s.last_name, s.family_id, child_plan, p.father, p.mother, u.email)
        .add_columns(u.first_name.label("p_first"), u.last_name.label("p_last"))
        .join(users_t, u.id == s.family_id)
        .outerjoin(family_parents_t, p.family_id == s.family_id)
        .outerjoin(student_plans_t, student_plans_t.c.student_id == s.id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == s.family_id)
        .where(s.id.in_(here), u.is_active.is_(True))
        .order_by(func.lower(u.last_name), func.lower(u.first_name), u.id, s.id)
    )
    open_charges: dict[int, list] = {}
    for c in await session.execute(select(charges_t).where(charges_t.c.period_end >= clock.school_today())):
        open_charges.setdefault(c.family_id, []).append(c)
    out: dict[int, dict] = {}
    for r in rows:
        names = {"first_name": r.p_first, "last_name": r.p_last, "email": r.email}
        parents = {"father": r.father or None, "mother": r.mother or None}
        family = out.setdefault(r.family_id, {"id": r.family_id, **names, **parents, "children": []})
        plan = r.plan or TuitionPlan.MONTHLY
        other = [
            quarter_of(c.period_start).end
            for c in open_charges.get(r.family_id, [])
            if c.plan != plan and (c.child_ids is None or r.id in c.child_ids)
        ]
        child = {"id": r.id, "first_name": r.first_name, "last_name": r.last_name, "plan": plan}
        family["children"].append({**child, "plan_starts": max(other) + timedelta(days=1) if other else None})
    unlinked = (
        await session.execute(
            select(func.count(students_t.c.id.distinct()))
            .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
            .where(enrollments_t.c.status == EnrollmentStatus.APPROVED, students_t.c.family_id.is_(None))
        )
    ).scalar_one()
    return {
        "families": list(out.values()),
        # Children without a family account can't be billed; the Principal is told how many.
        "children_without_family": unlinked,
    }


async def payment_list(session: AsyncSession, day: date) -> list[dict]:
    """A row per approved child for the Excel list, with the bill that covers them for the month of `day`."""
    s, u, p = students_t.c, users_t.c, family_parents_t.c
    here = select(enrollments_t.c.student_id).where(enrollments_t.c.status == EnrollmentStatus.APPROVED)
    stmt = (
        select(s.id, s.first_name, s.last_name, s.family_id, u.email, p.father, p.mother, child_plan)
        .add_columns(u.first_name.label("p_first"), u.last_name.label("p_last"))
        .outerjoin(users_t, u.id == s.family_id)
        .outerjoin(family_parents_t, p.family_id == s.family_id)
        .outerjoin(student_plans_t, student_plans_t.c.student_id == s.id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == s.family_id)
        .where(s.id.in_(here))
        .order_by(func.lower(s.last_name), func.lower(s.first_name), s.id)
    )
    bills: dict[int, list[dict]] = {}
    for c in await _charges(session, charges_t.c.period_start <= day, charges_t.c.period_end >= day):
        bills.setdefault(c["family_id"], []).append(c)
    out = []
    for r in await session.execute(stmt):
        mine = [c for c in bills.get(r.family_id, []) if c["child_ids"] is None or r.id in c["child_ids"]]
        bill = mine[0] if mine else None
        out.append(
            {
                "Student": f"{r.first_name} {r.last_name}",
                "Parent account": f"{r.p_first} {r.p_last}, {r.email}" if r.email else "None yet",
                "Father's name": r.father or None,
                "Mother's name": r.mother or None,
                "Plan": (r.plan or TuitionPlan.MONTHLY).value.capitalize() if r.email else None,
                "For": bill["label"] if bill else f"{day:%B %Y}",
                "Still owed on the bill": bill["balance_cents"] / 100 if bill else None,
                "Paid": ("No" if bill["balance_cents"] else "Yes") if bill else None,
                "Student no.": r.id,
            }
        )
    return out
