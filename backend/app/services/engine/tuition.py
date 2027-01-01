"""Tuition charges and payments. The app records payments made elsewhere; it never moves money."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import clock
from app.core.errors import DomainError, not_found
from app.core.school_year import Span, month_of, next_month, quarter_of
from app.models import (
    charges_t,
    enrollments_t,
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
from app.services.engine.tx import Actor, EngineTx
from app.services.queries.tuition import child_plan

# Charges appear this long before they're due, so parents can see (and pay) them early.
SHOW_DAYS_BEFORE_DUE = 14
# A family that joins after the due date gets this long before their first charge is late.
LATE_JOINER_DAYS = 7
# From the due date on, unpaid families are reminded this often until the payment is recorded.
REMIND_EVERY_DAYS = 2
# When a parent says they paid, reminders wait this long for the Principal to check.
NOTICE_PAUSE_DAYS = 7
REMIND_FROM_HOUR = 9  # school time, so nobody is emailed in the night


def child_fee(place: int, fee_cents: int, sibling_discount_percent: int, free_from_child: int | None = None) -> int:
    """What the family's `place`-th child (from 1, in the order they were added) costs: the full fee for the
    first, the discounted fee after that, and nothing from `free_from_child` on."""
    if free_from_child and place >= free_from_child:
        return 0
    return fee_cents if place == 1 else round(fee_cents * (100 - sibling_discount_percent) / 100)


def fee_for(children: int, fee_cents: int, sibling_discount_percent: int, free_from_child: int | None = None) -> int:
    """A whole family on one plan."""
    places = range(1, children + 1)
    return sum(child_fee(n, fee_cents, sibling_discount_percent, free_from_child) for n in places)


async def get_settings_row(tx: EngineTx) -> Any | None:
    return (await tx.session.execute(select(tuition_settings_t))).mappings().first()


async def save_settings(tx: EngineTx, actor: Actor, values: dict[str, Any]) -> None:
    values = {**values, "updated_at": clock.utcnow()}
    stmt = pg_insert(tuition_settings_t).values(id=1, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=values))
    tx.audit(
        actor,
        "tuition.settings_saved",
        "tuition",
        None,
        **{k: v for k, v in values.items() if isinstance(v, int)},
    )
    await sync_charges(tx)


async def settings_effect(tx: EngineTx, actor: Actor, values: dict[str, Any]) -> dict[str, int]:
    """Saves the fees and says what that did to the bills. For a preview, which undoes the transaction."""

    async def amounts() -> dict[int, int]:
        return dict((await tx.session.execute(select(charges_t.c.id, charges_t.c.amount_cents))).tuples().all())

    before = await amounts()
    await save_settings(tx, actor, values)
    after = await amounts()
    return {
        "added": len(after.keys() - before.keys()),
        "removed": len(before.keys() - after.keys()),
        "changed": sum(before[i] != after[i] for i in before.keys() & after.keys()),
        "before_cents": sum(before.values()),
        "after_cents": sum(after.values()),
    }


async def set_plan(tx: EngineTx, actor: Actor, family_id: int, plan: TuitionPlan, *, sync: bool = True) -> None:
    """Switches how all of a family's children are paid for. Bills nobody has touched are replaced; what has
    been paid toward stays, and the children on it change with the next quarter."""
    if not (await tx.session.execute(select(users_t.c.id).where(users_t.c.id == family_id))).first():
        raise not_found("Family")
    stmt = pg_insert(family_plans_t).values(family_id=family_id, plan=plan)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["family_id"], set_={"plan": plan}))
    own = select(students_t.c.id).where(students_t.c.family_id == family_id)
    await tx.session.execute(delete(student_plans_t).where(student_plans_t.c.student_id.in_(own)))
    tx.audit(actor, "tuition.plan_set", "user", family_id, plan=plan.value)
    if sync:
        await sync_charges(tx)


async def set_student_plan(
    tx: EngineTx, actor: Actor, student_id: int, plan: TuitionPlan, *, sync: bool = True
) -> None:
    """Switches how one child is paid for. Brothers and sisters keep their plan."""
    s = students_t.c
    family_id = (await tx.session.execute(select(s.family_id).where(s.id == student_id))).scalar_one_or_none()
    if family_id is None:
        raise not_found("Student with a family account")
    stmt = (
        select(s.id, child_plan)
        .outerjoin(student_plans_t, student_plans_t.c.student_id == s.id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == s.family_id)
        .where(s.family_id == family_id)
    )
    plans = {r.id: r.plan or TuitionPlan.MONTHLY for r in await tx.session.execute(stmt)} | {student_id: plan}
    if len(set(plans.values())) == 1:  # all the same: say so once, and a new brother or sister follows it
        await set_plan(tx, actor, family_id, plan, sync=sync)
        return
    stmt = pg_insert(student_plans_t).values([{"student_id": i, "plan": p} for i, p in plans.items()])
    await tx.session.execute(
        stmt.on_conflict_do_update(index_elements=["student_id"], set_={"plan": stmt.excluded.plan})
    )
    tx.audit(actor, "tuition.plan_set", "student", student_id, plan=plan.value)
    if sync:
        await sync_charges(tx)


@dataclass
class _Child:
    id: int
    name: str
    since: date  # approved, at the school
    plan: TuitionPlan


async def _billed_children(session: AsyncSession) -> dict[int, list[_Child]]:
    """Each family's approved children, in the order they were added, which is the order discounts go by."""
    s, e = students_t.c, enrollments_t.c
    stmt = (
        select(s.family_id, s.id, s.first_name, s.last_name, child_plan)
        .add_columns(func.min(func.coalesce(e.decided_at, e.created_at)).label("since"))
        .join(enrollments_t, e.student_id == s.id)
        .join(users_t, users_t.c.id == s.family_id)
        .outerjoin(student_plans_t, student_plans_t.c.student_id == s.id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == s.family_id)
        .where(e.status == EnrollmentStatus.APPROVED, users_t.c.is_active.is_(True))
        .group_by(s.id, student_plans_t.c.plan, family_plans_t.c.plan)
        .order_by(s.id)
    )
    zone = clock.school_now().tzinfo
    out = defaultdict(list)
    for r in await session.execute(stmt):
        since = r.since.astimezone(zone).date()
        out[r.family_id].append(_Child(r.id, f"{r.first_name} {r.last_name}", since, r.plan or TuitionPlan.MONTHLY))
    return out


def _billed_months(s: dict[str, Any]) -> dict[Span, list[Span]]:
    """quarter -> its billed months"""
    months: dict[Span, list[Span]] = defaultdict(list)
    day = s["first_month"].replace(day=1)
    while day <= s["last_month"]:
        months[quarter_of(day)].append(month_of(day))
        day = next_month(day)
    return months


async def sync_charges(tx: EngineTx) -> None:
    """Brings charges up to date with the fees, plans and approved enrollments. Safe to run any time.

    Creates what's missing, and re-prices or replaces current or coming charges nobody has touched: paid
    toward, edited, or said they paid. Those not due yet also follow changes to the due day and the billed
    months. A family has one charge per period and plan, for the children on that plan. A child is billed only
    from the month it was approved, or its brother or sister on the same plan was."""
    s = await get_settings_row(tx)
    if s is None:
        return
    today = clock.school_today()
    families = await _billed_children(tx.session)
    paid = (
        select(payments_t.c.charge_id, func.sum(payments_t.c.amount_cents).label("paid"))
        .group_by(payments_t.c.charge_id)
        .subquery()
    )
    existing: dict[int, list[Any]] = defaultdict(list)
    for c in await tx.session.execute(
        select(charges_t, paid.c.paid, payment_notices_t.c.id.label("notice"))
        .outerjoin(paid, paid.c.charge_id == charges_t.c.id)
        .outerjoin(payment_notices_t, payment_notices_t.c.charge_id == charges_t.c.id)
    ):
        existing[c.family_id].append(c)

    def untouched(c: Any) -> bool:
        return not c.locked and not c.paid and c.notice is None

    months = _billed_months(s)
    spans_by_plan = {
        TuitionPlan.MONTHLY: {m.start: m for billed in months.values() for m in billed},
        TuitionPlan.QUARTERLY: {
            billed[0].start: Span(billed[0].start, billed[-1].end, quarter.label) for quarter, billed in months.items()
        },
    }

    stale: set[int] = set()
    for family_id, charges in existing.items():
        for c in charges:
            if untouched(c) and (
                # Nobody is left enrolled, and the period hasn't started.
                (family_id not in families and c.period_start > today)
                # The billed months changed, and it isn't due yet.
                or (c.period_start not in spans_by_plan[c.plan] and c.due_date > today)
            ):
                stale.add(c.id)

    fees = {TuitionPlan.MONTHLY: s["monthly_cents"], TuitionPlan.QUARTERLY: s["quarterly_cents"]}
    for family_id, children in families.items():
        place = {child.id: n for n, child in enumerate(children, start=1)}
        for quarter, quarter_months in months.items():
            here = [
                c for c in existing[family_id] if quarter.start <= c.period_start <= quarter.end and c.id not in stale
            ]
            wanted: dict[TuitionPlan, list[_Child]] = defaultdict(list)
            for child in children:
                wanted[_plan_in(quarter, child, here, untouched, today)].append(child)
            for plan, group in list(wanted.items()):
                discount = s["sibling_discount_percent"], s["free_from_child"]
                amount = sum(child_fee(place[child.id], fees[plan], *discount) for child in group)
                if amount == 0 and fees[plan]:  # only free children: there's no bill to send
                    del wanted[plan]
                    continue
                terms = {
                    "amount_cents": amount,
                    "full_cents": fees[plan] * len(group),
                    "children": len(group),
                    "child_ids": [child.id for child in group],
                    "child_names": ", ".join(child.name for child in group),
                }
                spans = quarter_months
                if plan == TuitionPlan.QUARTERLY:
                    spans = [spans_by_plan[plan][quarter_months[0].start]]
                for span in spans:
                    if span.end < min(child.since for child in group):
                        continue
                    current = next((c for c in here if c.plan == plan and c.period_start == span.start), None)
                    if current is None and plan == TuitionPlan.QUARTERLY:  # paid before the billed months changed
                        current = next((c for c in here if c.plan == plan), None)
                    due = span.start.replace(day=s["due_day"])
                    if current is None:
                        await _add_charge(tx, family_id, plan, span, due, terms, today)
                    elif span.end >= today and untouched(current):
                        await _update_charge(tx, current, span, due, terms, today)
            # The children on it moved to the other plan. If they left the school instead, a period that has
            # started stays for the Principal to decide.
            for c in here:
                if c.plan not in wanted and c.period_end >= today and untouched(c):
                    moved = c.child_ids is None or any(i in place for i in c.child_ids)
                    if moved or c.period_start > today:
                        stale.add(c.id)
    if stale:
        await tx.session.execute(delete(charges_t).where(charges_t.c.id.in_(stale)))


async def forecast(session: AsyncSession, until: date) -> tuple[list[dict[str, Any]], int]:
    """Bills due by `until` that haven't been made yet, worked out as sync_charges will if nothing changes, as
    {plan, due_date, amount_cents}. And how many children are free now."""
    s = (await session.execute(select(tuition_settings_t))).mappings().first()
    if s is None:
        return [], 0
    today = clock.school_today()
    families = await _billed_children(session)
    has_payment = select(payments_t.c.id).where(payments_t.c.charge_id == charges_t.c.id).exists()
    has_notice = select(payment_notices_t.c.id).where(payment_notices_t.c.charge_id == charges_t.c.id).exists()
    existing: dict[int, list[Any]] = defaultdict(list)
    for c in await session.execute(select(charges_t, has_payment.label("paid"), has_notice.label("notice"))):
        existing[c.family_id].append(c)

    def untouched(c: Any) -> bool:
        return not (c.locked or c.paid or c.notice)

    fees = {TuitionPlan.MONTHLY: s["monthly_cents"], TuitionPlan.QUARTERLY: s["quarterly_cents"]}
    out = []
    for family_id, children in families.items():
        place = {child.id: n for n, child in enumerate(children, start=1)}
        for quarter, months in _billed_months(dict(s)).items():
            if quarter.end < today or quarter.start > until:
                continue
            here = [c for c in existing[family_id] if quarter.start <= c.period_start <= quarter.end]
            made = {(c.plan, c.period_start) for c in here}
            groups: dict[TuitionPlan, list[_Child]] = defaultdict(list)
            for child in children:
                groups[_plan_in(quarter, child, here, untouched, today)].append(child)
            for plan, group in groups.items():
                if plan == TuitionPlan.QUARTERLY and any(c.plan == plan for c in here):
                    continue
                terms = s["sibling_discount_percent"], s["free_from_child"]
                amount = sum(child_fee(place[child.id], fees[plan], *terms) for child in group)
                for span in months if plan == TuitionPlan.MONTHLY else months[:1]:
                    due = span.start.replace(day=s["due_day"])
                    if amount and today <= due <= until and (plan, span.start) not in made:
                        out.append({"plan": plan, "due_date": due, "amount_cents": amount})
    first_free = s["free_from_child"]
    free = sum(max(len(c) - first_free + 1, 0) for c in families.values()) if first_free else 0
    return out, free


def covers(charge: Any, student_id: int) -> bool:
    return charge.child_ids is None or student_id in charge.child_ids


def _plan_in(quarter: Span, child: _Child, charges: list[Any], untouched: Callable[[Any], bool], today: date):
    """The plan a child is on for a quarter: its own, unless a bill that can't be changed any more already
    has it on the other one, so nobody is billed twice or skipped. `charges` are the family's in that quarter."""
    fixed = {c.plan for c in charges if covers(c, child.id) and (not untouched(c) or c.period_end < today)}
    if not fixed and quarter.end < today:  # over: nothing new is made for a child that joined it late
        fixed = {c.plan for c in charges}
    return child.plan if child.plan in fixed or not fixed else next(iter(fixed))


async def _add_charge(
    tx: EngineTx, family_id: int, plan: TuitionPlan, span: Span, due: date, terms: dict[str, Any], today: date
) -> None:
    if due - timedelta(days=SHOW_DAYS_BEFORE_DUE) > today:
        return
    if due < today <= span.end:
        due = today + timedelta(days=LATE_JOINER_DAYS)
    period = {"label": span.label, "period_start": span.start, "period_end": span.end, "due_date": due}
    values = {"family_id": family_id, "plan": plan, **period, **terms, "created_at": clock.utcnow()}
    await tx.session.execute(insert(charges_t).values(**values))


async def _update_charge(tx: EngineTx, current: Any, span: Span, due: date, terms: dict[str, Any], today: date) -> None:
    values = terms if any(getattr(current, k) != v for k, v in terms.items()) else {}
    created = current.created_at.astimezone(clock.school_now().tzinfo).date()
    joined_late = created > span.start and current.due_date == created + timedelta(LATE_JOINER_DAYS)
    if due != current.due_date and min(due, current.due_date) > today and not joined_late:
        values = {**values, "due_date": due, "reminded_before_at": None}
    if values:
        await tx.session.execute(update(charges_t).where(charges_t.c.id == current.id).values(**values))


async def _require_charge(tx: EngineTx, charge_id: int) -> tuple[Any, int]:
    charge = (await tx.session.execute(select(charges_t).where(charges_t.c.id == charge_id))).mappings().first()
    if charge is None:
        raise not_found("Charge")
    paid = (
        await tx.session.execute(
            select(func.coalesce(func.sum(payments_t.c.amount_cents), 0)).where(payments_t.c.charge_id == charge_id)
        )
    ).scalar_one()
    return charge, paid


async def set_amount(tx: EngineTx, actor: Actor, charge_id: int, amount_cents: int) -> None:
    """Changes what a family owes for one period (0 waives it)."""
    charge, paid = await _require_charge(tx, charge_id)
    if amount_cents < paid:
        raise DomainError("BELOW_PAID", "They've already paid more than that. Remove a payment first.")
    await tx.session.execute(
        update(charges_t).where(charges_t.c.id == charge_id).values(amount_cents=amount_cents, locked=True)
    )
    tx.audit(actor, "tuition.amount_changed", "charge", charge_id, before=charge["amount_cents"], after=amount_cents)


async def record_payment(tx: EngineTx, actor: Actor, charge_id: int, values: dict[str, Any]) -> int:
    charge, paid = await _require_charge(tx, charge_id)
    balance = charge["amount_cents"] - paid
    if values["amount_cents"] > balance:
        raise DomainError(
            "MORE_THAN_OWED",
            f"Only ${balance / 100:,.2f} is still owed for {charge['label']}."
            if balance
            else f"{charge['label']} is already paid in full.",
        )
    if values["paid_on"] > clock.school_today():
        raise DomainError("FUTURE_DATE", "The payment date can't be in the future.", status_code=422)
    payment_id = (
        await tx.session.execute(
            insert(payments_t)
            .values(charge_id=charge_id, recorded_by=actor.id, created_at=clock.utcnow(), **values)
            .returning(payments_t.c.id)
        )
    ).scalar_one()
    await tx.session.execute(delete(payment_notices_t).where(payment_notices_t.c.charge_id == charge_id))
    tx.audit(
        actor,
        "payment.recorded",
        "charge",
        charge_id,
        payment_id=payment_id,
        amount_cents=values["amount_cents"],
        method=values["method"].value,
    )
    return payment_id


async def _require_own_charge(tx: EngineTx, actor: Actor, charge_id: int) -> tuple[Any, int]:
    charge, paid = await _require_charge(tx, charge_id)
    if charge["family_id"] != actor.id:
        raise not_found("Charge")
    return charge, paid


async def save_receipt_address(tx: EngineTx, actor: Actor, address: str) -> None:
    a = receipt_addresses_t
    if address:
        stmt = pg_insert(a).values(user_id=actor.id, address=address)
        await tx.session.execute(stmt.on_conflict_do_update(index_elements=["user_id"], set_={"address": address}))
    else:
        await tx.session.execute(delete(a).where(a.c.user_id == actor.id))
    tx.audit(actor, "receipt.address_saved", "user", actor.id)  # the address itself stays out of the log


async def notify_paid(tx: EngineTx, actor: Actor, charge_id: int, values: dict[str, Any]) -> None:
    """A parent says they sent money. Nothing counts as paid until the Principal confirms it."""
    charge, paid = await _require_own_charge(tx, actor, charge_id)
    if values["amount_cents"] > charge["amount_cents"] - paid:
        raise DomainError("MORE_THAN_OWED", "That's more than is still owed. Check the amount.")
    if values["sent_on"] > clock.school_today():
        raise DomainError("FUTURE_DATE", "The date can't be in the future.", status_code=422)
    values = {**values, "created_at": clock.utcnow()}
    stmt = pg_insert(payment_notices_t).values(charge_id=charge_id, **values)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["charge_id"], set_=values))
    tx.audit(actor, "payment.notified", "charge", charge_id, amount_cents=values["amount_cents"])


async def withdraw_notice(tx: EngineTx, actor: Actor, charge_id: int) -> None:
    await _require_own_charge(tx, actor, charge_id)
    await tx.session.execute(delete(payment_notices_t).where(payment_notices_t.c.charge_id == charge_id))
    tx.audit(actor, "payment.notice_withdrawn", "charge", charge_id)


async def _require_notice(tx: EngineTx, notice_id: int) -> Any:
    stmt = select(payment_notices_t).where(payment_notices_t.c.id == notice_id)
    notice = (await tx.session.execute(stmt)).mappings().first()
    if notice is None:
        raise not_found("Payment notice")
    return notice


async def confirm_notice(tx: EngineTx, actor: Actor, notice_id: int) -> int:
    n = await _require_notice(tx, notice_id)
    values = {"amount_cents": n["amount_cents"], "method": n["method"], "paid_on": n["sent_on"], "note": n["note"]}
    return await record_payment(tx, actor, n["charge_id"], values)


async def reject_notice(tx: EngineTx, actor: Actor, notice_id: int) -> None:
    """The money didn't arrive: tells the parent, and reminders start again."""
    n = await _require_notice(tx, notice_id)
    await tx.session.execute(delete(payment_notices_t).where(payment_notices_t.c.id == notice_id))
    who = (
        await tx.session.execute(
            select(users_t.c.email, users_t.c.first_name, charges_t.c.label)
            .join(charges_t, charges_t.c.family_id == users_t.c.id)
            .where(charges_t.c.id == n["charge_id"])
        )
    ).one()
    amount = f"${n['amount_cents'] / 100:,.2f}"
    tx.email(who.email, "payment_not_found", first_name=who.first_name, label=who.label, amount=amount)
    tx.audit(actor, "payment.notice_rejected", "charge", n["charge_id"], amount_cents=n["amount_cents"])


async def remove_payment(tx: EngineTx, actor: Actor, payment_id: int) -> None:
    """Takes back a payment entered by mistake. The audit log keeps what it was."""
    row = (
        await tx.session.execute(delete(payments_t).where(payments_t.c.id == payment_id).returning(payments_t))
    ).first()
    if row is None:
        raise not_found("Payment")
    tx.audit(
        actor,
        "payment.removed",
        "charge",
        row.charge_id,
        payment_id=payment_id,
        amount_cents=row.amount_cents,
        method=row.method.value,
        paid_on=row.paid_on.isoformat(),
    )


def days_before(settings: Any, plan: TuitionPlan) -> int:
    """How long before the due date a family on this plan gets its first reminder."""
    return settings["remind_days_before_quarterly" if plan == TuitionPlan.QUARTERLY else "remind_days_before"]


async def send_reminders(tx: EngineTx) -> int:
    """Emails families about unpaid tuition: once a few days before the due date, then on it and every
    REMIND_EVERY_DAYS after, until it's paid (or waived). Everything overdue goes in one email."""
    s = await get_settings_row(tx)
    now = clock.school_now()
    if s is None or not s["reminders_on"] or now.hour < REMIND_FROM_HOUR:
        return 0
    today = now.date()

    def day(moment) -> date:
        return moment.astimezone(now.tzinfo).date()

    paid = (
        select(func.coalesce(func.sum(payments_t.c.amount_cents), 0))
        .where(payments_t.c.charge_id == charges_t.c.id)
        .scalar_subquery()
    )
    rows = (
        await tx.session.execute(
            select(charges_t, paid.label("paid"), users_t.c.email, users_t.c.first_name)
            .join(users_t, users_t.c.id == charges_t.c.family_id)
            .where(
                charges_t.c.amount_cents > paid,
                users_t.c.is_active.is_(True),
                or_(
                    *(
                        and_(
                            charges_t.c.plan == plan,
                            charges_t.c.due_date <= today + timedelta(days=days_before(s, plan)),
                        )
                        for plan in TuitionPlan
                    )
                ),
                ~select(payment_notices_t.c.id)
                .where(
                    payment_notices_t.c.charge_id == charges_t.c.id,
                    payment_notices_t.c.created_at > clock.utcnow() - timedelta(days=NOTICE_PAUSE_DAYS),
                )
                .exists(),
            )
            .order_by(charges_t.c.family_id, charges_t.c.period_start)
        )
    ).all()

    overdue: dict[int, list[Any]] = defaultdict(list)
    batches: list[tuple[list[Any], bool]] = []  # (charges in one email, due now?)
    for c in rows:
        if c.due_date > today:
            if c.reminded_before_at is None:
                batches.append(([c], False))
        # A charge added after its due date (say, when fees are first set up mid-year) waits a week, so
        # the Principal can record what was already paid before anyone is chased for it.
        elif c.due_date >= day(c.created_at) or day(c.created_at) + timedelta(days=LATE_JOINER_DAYS) <= today:
            overdue[c.family_id].append(c)
    for charges in overdue.values():
        last = [day(c.reminded_due_at) for c in charges if c.reminded_due_at]
        newly_due = len(last) < len(charges)
        if newly_due or max(last) + timedelta(days=REMIND_EVERY_DAYS) <= today:
            batches.append((charges, True))

    # Two bills for one family can look alike, so these also say which children each is for.
    mixed = set(
        (
            await tx.session.execute(
                select(students_t.c.family_id).join(student_plans_t, student_plans_t.c.student_id == students_t.c.id)
            )
        ).scalars()
    )
    for charges, due_now in batches:
        tx.email(
            charges[0].email,
            "payment_reminder",
            first_name=charges[0].first_name,
            charges=[
                {
                    "label": f"{c.label} ({c.child_names})" if c.family_id in mixed else c.label,
                    "amount": f"${(c.amount_cents - c.paid) / 100:,.2f}",
                    "due_date": f"{c.due_date:%B} {c.due_date.day}, {c.due_date.year}",
                }
                for c in charges
            ],
            total=f"${sum(c.amount_cents - c.paid for c in charges) / 100:,.2f}",
            due_now=due_now,
            instructions=s["instructions"],
        )
        column = charges_t.c.reminded_due_at if due_now else charges_t.c.reminded_before_at
        await tx.session.execute(
            update(charges_t).where(charges_t.c.id.in_([c.id for c in charges])).values({column: clock.utcnow()})
        )
    return len(batches)
