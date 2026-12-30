"""Who owes what, who paid, and each family's own statement."""

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.models import (
    charges_t,
    enrollments_t,
    family_parents_t,
    family_plans_t,
    payment_notices_t,
    payments_t,
    receipt_addresses_t,
    students_t,
    tuition_settings_t,
    users_t,
)
from app.models.enums import EnrollmentStatus, TuitionPlan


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
    out = []
    for c in charges:
        mine = payments.get(c["id"], [])
        paid = sum(p["amount_cents"] for p in mine)
        out.append(
            {
                **c,
                "payments": mine,
                "notice": notices.get(c["id"]),
                "paid_cents": paid,
                "balance_cents": c["amount_cents"] - paid,
                "status": charge_status(c["amount_cents"], paid, c["due_date"], today),
            }
        )
    return out


async def family_charges(session: AsyncSession, family_id: int) -> list[dict]:
    return await _charges(session, charges_t.c.family_id == family_id)


async def report(session: AsyncSession, start: date, end: date) -> dict:
    """Every family billed for any part of start..end, with what they paid. A quarterly charge shows
    in each of its months, in full."""
    charges = await _charges(session, charges_t.c.period_start <= end, charges_t.c.period_end >= start)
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
    by_method: dict[str, int] = {}
    for c in charges:
        for p in c["payments"]:
            by_method[p["method"]] = by_method.get(p["method"], 0) + p["amount_cents"]
    return {
        "charges": charges,
        "billed_cents": sum(c["amount_cents"] for c in charges),
        "paid_cents": sum(c["paid_cents"] for c in charges),
        "balance_cents": sum(c["balance_cents"] for c in charges),
        "by_method": by_method,
    }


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
    if any(r["child_names"] is None for r in rows):  # billed before the names were kept
        kids = await session.execute(
            select(students_t.c.first_name, students_t.c.last_name)
            .where(students_t.c.family_id == family_id)
            .order_by(students_t.c.id)
        )
        names = [f"{k.first_name} {k.last_name}" for k in kids]
        for r in rows:
            if r["child_names"] is None and r["children"] == len(names):
                r["child_names"] = ", ".join(names)
    return rows


async def receipt_address(session: AsyncSession, user_id: int) -> str:
    a = receipt_addresses_t
    return (await session.execute(select(a.c.address).where(a.c.user_id == user_id))).scalar_one_or_none() or ""


async def overdue_families(session: AsyncSession) -> int:
    """How many families have an unpaid charge past its due date."""
    charges = await _charges(session, charges_t.c.due_date < clock.school_today())
    return len({c["family_id"] for c in charges if c["status"] == "overdue"})


async def families(session: AsyncSession) -> dict:
    """Every family with an approved child, and how they pay."""
    rows = await session.execute(
        select(
            users_t.c.id,
            users_t.c.first_name,
            users_t.c.last_name,
            users_t.c.email,
            family_plans_t.c.plan,
            func.count(students_t.c.id.distinct()).label("children"),
        )
        .join(students_t, students_t.c.family_id == users_t.c.id)
        .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == users_t.c.id)
        .where(enrollments_t.c.status == EnrollmentStatus.APPROVED, users_t.c.is_active.is_(True))
        .group_by(users_t.c.id, family_plans_t.c.plan)
        .order_by(func.lower(users_t.c.last_name), func.lower(users_t.c.first_name))
    )
    unlinked = (
        await session.execute(
            select(func.count(students_t.c.id.distinct()))
            .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
            .where(enrollments_t.c.status == EnrollmentStatus.APPROVED, students_t.c.family_id.is_(None))
        )
    ).scalar_one()
    return {
        "families": [{**r, "plan": r["plan"] or TuitionPlan.MONTHLY} for r in rows.mappings()],
        # Children without a family account can't be billed; the Principal is told how many.
        "children_without_family": unlinked,
    }


async def payment_list(session: AsyncSession, day: date) -> list[dict]:
    """A row per approved child for the Excel list, with their family's bill for the month of `day`."""
    s, u, p = students_t.c, users_t.c, family_parents_t.c
    here = select(enrollments_t.c.student_id).where(enrollments_t.c.status == EnrollmentStatus.APPROVED)
    stmt = (
        select(s.id, s.first_name, s.last_name, s.family_id, u.email, p.father, p.mother, family_plans_t.c.plan)
        .add_columns(u.first_name.label("p_first"), u.last_name.label("p_last"))
        .outerjoin(users_t, u.id == s.family_id)
        .outerjoin(family_parents_t, p.family_id == s.family_id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == s.family_id)
        .where(s.id.in_(here))
        .order_by(func.lower(s.last_name), func.lower(s.first_name), s.id)
    )
    bills = {
        c["family_id"]: c
        for c in await _charges(session, charges_t.c.period_start <= day, charges_t.c.period_end >= day)
    }
    out = []
    for r in await session.execute(stmt):
        bill = bills.get(r.family_id)
        out.append(
            {
                "Student": f"{r.first_name} {r.last_name}",
                "Parent account": f"{r.p_first} {r.p_last}, {r.email}" if r.email else "None yet",
                "Father's name": r.father or None,
                "Mother's name": r.mother or None,
                "Plan": (r.plan or TuitionPlan.MONTHLY).value.capitalize() if r.email else None,
                "For": bill["label"] if bill else f"{day:%B %Y}",
                "Family still owes": bill["balance_cents"] / 100 if bill else None,
                "Paid": ("No" if bill["balance_cents"] else "Yes") if bill else None,
                "Student no.": r.id,
            }
        )
    return out
