"""Tuition charges and payments. The app records payments made elsewhere; it never moves money."""

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from sqlalchemy import and_, delete, func, insert, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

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
    students_t,
    tuition_settings_t,
    users_t,
)
from app.models.enums import EnrollmentStatus, TuitionPlan
from app.services.engine.tx import Actor, EngineTx

# Charges appear this long before they're due, so parents can see (and pay) them early.
SHOW_DAYS_BEFORE_DUE = 14
# A family that joins after the due date gets this long before their first charge is late.
LATE_JOINER_DAYS = 7
# From the due date on, unpaid families are reminded this often until the payment is recorded.
REMIND_EVERY_DAYS = 2
# When a parent says they paid, reminders wait this long for the Principal to check.
NOTICE_PAUSE_DAYS = 7
REMIND_FROM_HOUR = 9  # school time, so nobody is emailed in the night


def fee_for(children: int, fee_cents: int, sibling_discount_percent: int) -> int:
    """Full fee for the first child, the discounted fee for each one after."""
    if children <= 0:
        return 0
    sibling = round(fee_cents * (100 - sibling_discount_percent) / 100)
    return fee_cents + (children - 1) * sibling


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


async def set_plan(tx: EngineTx, actor: Actor, family_id: int, plan: TuitionPlan, *, sync: bool = True) -> None:
    """Switches how a family pays. Untouched current and coming charges are replaced; once something
    has been paid in a quarter, that quarter finishes on the old plan."""
    if not (await tx.session.execute(select(users_t.c.id).where(users_t.c.id == family_id))).first():
        raise not_found("Family")
    stmt = pg_insert(family_plans_t).values(family_id=family_id, plan=plan)
    await tx.session.execute(stmt.on_conflict_do_update(index_elements=["family_id"], set_={"plan": plan}))
    await tx.session.execute(
        delete(charges_t).where(
            charges_t.c.family_id == family_id,
            charges_t.c.plan != plan,
            charges_t.c.period_end >= clock.school_today(),
            charges_t.c.locked.is_(False),
            ~select(payments_t.c.id).where(payments_t.c.charge_id == charges_t.c.id).exists(),
            ~select(payment_notices_t.c.id).where(payment_notices_t.c.charge_id == charges_t.c.id).exists(),
        )
    )
    tx.audit(actor, "tuition.plan_set", "user", family_id, plan=plan.value)
    if sync:
        await sync_charges(tx)


async def sync_charges(tx: EngineTx) -> None:
    """Brings charges up to date with the fees and approved enrollments. Safe to run any time.

    Creates what's missing, and re-prices current or coming charges nobody has touched: paid toward,
    edited, or said they paid. Those not due yet also follow changes to the due day and the billed months.
    A family is billed only from the month its first child was approved."""
    s = await get_settings_row(tx)
    if s is None:
        return
    today = clock.school_today()
    families = (
        await tx.session.execute(
            select(
                students_t.c.family_id,
                func.count(students_t.c.id.distinct()).label("children"),
                func.min(func.coalesce(enrollments_t.c.decided_at, enrollments_t.c.created_at)).label("since"),
                family_plans_t.c.plan,
            )
            .join(enrollments_t, enrollments_t.c.student_id == students_t.c.id)
            .join(users_t, users_t.c.id == students_t.c.family_id)
            .outerjoin(family_plans_t, family_plans_t.c.family_id == students_t.c.family_id)
            .where(enrollments_t.c.status == EnrollmentStatus.APPROVED, users_t.c.is_active.is_(True))
            .group_by(students_t.c.family_id, family_plans_t.c.plan)
        )
    ).all()
    names: dict[int, list[str]] = defaultdict(list)
    for r in await tx.session.execute(
        select(students_t.c.family_id, students_t.c.first_name, students_t.c.last_name)
        .where(
            students_t.c.id.in_(
                select(enrollments_t.c.student_id).where(enrollments_t.c.status == EnrollmentStatus.APPROVED)
            )
        )
        .order_by(students_t.c.id)
    ):
        names[r.family_id].append(f"{r.first_name} {r.last_name}")
    paid = (
        select(payments_t.c.charge_id, func.sum(payments_t.c.amount_cents).label("paid"))
        .group_by(payments_t.c.charge_id)
        .subquery()
    )
    existing: dict[int, dict[date, Any]] = defaultdict(dict)
    for c in await tx.session.execute(
        select(charges_t, paid.c.paid, payment_notices_t.c.id.label("notice"))
        .outerjoin(paid, paid.c.charge_id == charges_t.c.id)
        .outerjoin(payment_notices_t, payment_notices_t.c.charge_id == charges_t.c.id)
    ):
        existing[c.family_id][c.period_start] = c

    def untouched(c: Any) -> bool:
        return not c.locked and not c.paid and c.notice is None

    # Nobody left enrolled: drop charges for periods that haven't started and nobody touched.
    enrolled = {f.family_id for f in families}
    stale = [
        c.id
        for fid, by_start in existing.items()
        if fid not in enrolled
        for c in by_start.values()
        if c.period_start > today and untouched(c)
    ]
    if stale:
        await tx.session.execute(delete(charges_t).where(charges_t.c.id.in_(stale)))

    months: dict[Span, list[Span]] = defaultdict(list)  # quarter -> its billed months
    day = s["first_month"].replace(day=1)
    while day <= s["last_month"]:
        months[quarter_of(day)].append(month_of(day))
        day = next_month(day)

    # The billed months changed: drop charges that no longer fit and aren't due yet.
    spans_by_plan = {
        TuitionPlan.MONTHLY: {m.start: m for billed in months.values() for m in billed},
        TuitionPlan.QUARTERLY: {
            billed[0].start: Span(billed[0].start, billed[-1].end, quarter.label) for quarter, billed in months.items()
        },
    }
    for by_start in existing.values():
        for start, c in list(by_start.items()):
            if start not in spans_by_plan[c.plan] and c.due_date > today and untouched(c):
                await tx.session.execute(delete(charges_t).where(charges_t.c.id == c.id))
                del by_start[start]

    for fam in families:
        since = fam.since.astimezone(clock.school_now().tzinfo).date()
        mine = existing[fam.family_id]
        for quarter, quarter_months in months.items():
            begun = {c.plan for start, c in mine.items() if quarter.start <= start <= quarter.end}
            # A quarter keeps the plan it began on, so a family is never billed twice or skipped.
            plan = next(iter(begun)) if len(begun) == 1 else fam.plan or TuitionPlan.MONTHLY
            if plan == TuitionPlan.QUARTERLY:
                spans = [spans_by_plan[plan][quarter_months[0].start]]
                fee = s["quarterly_cents"]
            else:
                spans, fee = quarter_months, s["monthly_cents"]
            amount = fee_for(fam.children, fee, s["sibling_discount_percent"])
            for span in spans:
                due = span.start.replace(day=s["due_day"])
                if span.end < since:
                    continue
                current = mine.get(span.start)
                if current is None and plan == TuitionPlan.QUARTERLY:  # paid before the billed months changed
                    current = next((c for start, c in mine.items() if quarter.start <= start <= quarter.end), None)
                if current is None:
                    if due - timedelta(days=SHOW_DAYS_BEFORE_DUE) > today:
                        continue
                    if due < today <= span.end:
                        due = today + timedelta(days=LATE_JOINER_DAYS)
                    await tx.session.execute(
                        insert(charges_t).values(
                            family_id=fam.family_id,
                            plan=plan,
                            label=span.label,
                            period_start=span.start,
                            period_end=span.end,
                            due_date=due,
                            children=fam.children,
                            child_names=", ".join(names[fam.family_id]),
                            amount_cents=amount,
                            created_at=clock.utcnow(),
                        )
                    )
                elif span.end >= today and untouched(current):
                    values: dict[str, Any] = {}
                    now = {
                        "amount_cents": amount,
                        "children": fam.children,
                        "child_names": ", ".join(names[fam.family_id]),
                    }
                    if any(getattr(current, k) != v for k, v in now.items()):
                        values = now
                    created = current.created_at.astimezone(clock.school_now().tzinfo).date()
                    joined_late = created > span.start and current.due_date == created + timedelta(LATE_JOINER_DAYS)
                    if due != current.due_date and min(due, current.due_date) > today and not joined_late:
                        values |= {"due_date": due, "reminded_before_at": None}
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

    for charges, due_now in batches:
        tx.email(
            charges[0].email,
            "payment_reminder",
            first_name=charges[0].first_name,
            charges=[
                {
                    "label": c.label,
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
