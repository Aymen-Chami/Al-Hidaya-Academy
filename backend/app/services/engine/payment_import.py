"""Payments from an Excel list (Principal only): finds each child, sets how it's paid for, and records
the payments marked as made."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core import clock
from app.core.errors import DomainError
from app.models import charges_t, family_parents_t, family_plans_t, payments_t, student_plans_t, students_t, users_t
from app.models.enums import PaymentMethod, Role, TuitionPlan
from app.services.attendance_xlsx import split_name
from app.services.engine import tuition
from app.services.engine.people import create_user, link_to_family
from app.services.engine.tx import Actor, EngineTx
from app.services.payments_xlsx import PaymentRow
from app.services.queries.tuition import child_plan


class ProblemError(Exception):
    """This row can't be used; the others go on."""


@dataclass
class _Child:
    id: int
    family_id: int | None
    email: str | None  # of the parent's account
    parent: str  # the account's name
    parents: set[str]  # every name known for this child's parents


def _key(text: str) -> str:
    return " ".join(text.lower().split())


async def _children(tx: EngineTx) -> dict[str, list[_Child]]:
    s, u, p = students_t.c, users_t.c, family_parents_t.c
    stmt = (
        select(s.id, s.family_id, s.first_name, s.last_name, u.email, u.first_name, u.last_name, p.father, p.mother)
        .outerjoin(users_t, u.id == s.family_id)
        .outerjoin(family_parents_t, p.family_id == s.family_id)
        .order_by(s.id)
    )
    out = defaultdict(list)
    for cid, family_id, first, last, email, p_first, p_last, father, mother in await tx.session.execute(stmt):
        parent = f"{p_first} {p_last}" if email else ""
        names = {_key(n) for n in (parent, father or "", mother or "") if n}
        out[_key(f"{first} {last}")].append(_Child(cid, family_id, email, parent, names))
    return out


def _find(children: dict[str, list[_Child]], r: PaymentRow) -> tuple[_Child, str | None]:
    """The child a row means, and a remark when the parents on the row aren't the ones on file. Children
    can share a name, so the number, an email or a parent's name decides; otherwise nobody is guessed."""
    same_name = children.get(_key(r.name), [])
    if not same_name:
        raise ProblemError("No child has this name. Check the spelling.")
    exact = [c for c in same_name if r.number and c.id == r.number]
    emails = {e for e in (r.father_email, r.mother_email) if e}
    names = {_key(n) for n in (r.father, r.mother) if n}
    known = [c for c in same_name if c.email in emails or c.parents & names]
    found = exact or known or same_name
    if len(found) > 1:
        raise ProblemError("More than one child has this name. Add a parent's email or the Student no.")
    child = found[0]
    doubt = child.email and (emails or names) and child not in known
    return child, f"The account on file is {child.parent}'s. Check it's the same family." if doubt else None


async def _account_for(tx: EngineTx, actor: Actor, r: PaymentRow) -> tuple[int, bool]:
    """The account a child without one should belong to: an existing one with either parent's email, or a
    new one the parent activates by signing up with that email. Nothing is emailed now."""
    options = [(e, n) for e, n in ((r.father_email, r.father), (r.mother_email, r.mother)) if e]
    if not options:
        raise ProblemError("This child isn't connected to a parent account. Add a parent's email to the row.")
    stmt = select(users_t.c.email, users_t.c.id, users_t.c.is_active).where(
        users_t.c.email.in_([e for e, _ in options])
    )
    accounts = {a.email: a for a in await tx.session.execute(stmt)}
    for email, _ in options:
        if account := accounts.get(email):
            if not account.is_active:
                raise ProblemError(f"The account for {email} is deactivated.")
            return account.id, False
    email, name = options[0]
    if not name:
        raise ProblemError("Add the parent's name next to their email, so an account can be made.")
    first, last = split_name(name)
    user_id = await create_user(
        tx,
        actor,
        email=email,
        first_name=first,
        last_name=last,
        display_name=None,
        phone=None,
        role=Role.FAMILY,
        send_invite=False,
    )
    return user_id, True


async def _save_parents(tx: EngineTx, family_id: int, r: PaymentRow) -> None:
    given = {k: v for k, v in (("father", r.father), ("mother", r.mother)) if v}
    if given:
        stmt = pg_insert(family_parents_t).values(family_id=family_id, **{"father": "", "mother": "", **given})
        await tx.session.execute(stmt.on_conflict_do_update(index_elements=["family_id"], set_=given))


async def _plan(tx: EngineTx, student_id: int) -> TuitionPlan:
    stmt = (
        select(child_plan)
        .select_from(students_t)
        .outerjoin(student_plans_t, student_plans_t.c.student_id == students_t.c.id)
        .outerjoin(family_plans_t, family_plans_t.c.family_id == students_t.c.family_id)
        .where(students_t.c.id == student_id)
    )
    return (await tx.session.execute(stmt)).scalar_one() or TuitionPlan.MONTHLY


async def _bill(tx: EngineTx, family_id: int, student_id: int, period: date | str | None, default: date) -> Any:
    c = charges_t.c
    charges = (await tx.session.execute(select(charges_t).where(c.family_id == family_id).order_by(c.id))).all()
    # A child's own bill. One that joined after its family's was paid isn't on it, but it's still theirs.
    charges.sort(key=lambda x: not tuition.covers(x, student_id))
    if isinstance(period, str):
        found = [x for x in charges if _key(x.label) == _key(period)]
        if not found:
            raise ProblemError(f'There\'s no bill called "{period[:60]}". Write a month, such as January 2027.')
        return found[0]
    day = period or default
    if found := [x for x in charges if x.period_start <= day <= x.period_end]:
        return found[0]
    raise ProblemError(
        f"This family has no bill for {day:%B %Y}. Bills appear 14 days before they're due, for families with an "
        "approved child."
    )


async def import_payments(tx: EngineTx, actor: Actor, rows: list[PaymentRow], default: date) -> dict[str, Any]:
    """`default` is a day in the month a row is for when it doesn't say. Uploading the same list again adds
    nothing: a payment that's already there, or a bill that's already settled, is only pointed out."""
    if await tuition.get_settings_row(tx) is None:
        raise DomainError("NO_FEES", "Set the fees first, under Fees and reminders.", status_code=422)
    children = await _children(tx)
    out: list[dict[str, Any]] = []
    families: dict[int, tuple[int, int]] = {}  # row -> family, child
    wanted: dict[int, TuitionPlan] = {}  # child -> plan

    # First who everyone is and how they pay, so the bills are right before payments go on them.
    for r in rows:
        line = {"row": r.row, "student": r.name, "parent": "", "status": "problem", "label": None}
        line |= {
            "amount_cents": None,
            "method": None,
            "paid_on": None,
            "detail": r.problem,
            "plan": None,
            "account": None,
        }
        out.append(line)
        if r.problem:
            continue
        try:
            child, line["detail"] = _find(children, r)
            if child.family_id is None:
                child.family_id, made = await _account_for(tx, actor, r)
                await link_to_family(tx, actor, child.id, child.family_id)
                line["account"] = "created" if made else "linked"
        except (ProblemError, DomainError) as exc:
            line["detail"] = getattr(exc, "message", None) or str(exc)
            continue
        family_id, _ = families[r.row] = (child.family_id, child.id)
        await _save_parents(tx, family_id, r)
        if r.plan:
            if wanted.setdefault(child.id, r.plan) != r.plan:
                line["detail"] = "Another row for this child has the other plan, so that one was used."
            elif r.plan != await _plan(tx, child.id):
                line["plan"] = r.plan
    for student_id, plan in wanted.items():
        if plan != await _plan(tx, student_id):
            await tuition.set_student_plan(tx, actor, student_id, plan, sync=False)
    await tuition.sync_charges(tx)

    u = users_t.c
    stmt = select(u.id, u.first_name, u.last_name).where(u.id.in_({family_id for family_id, _ in families.values()}))
    parents = {p.id: f"{p.first_name} {p.last_name}" for p in await tx.session.execute(stmt)}
    recorded: dict[int, list[Any]] = defaultdict(list)  # charge -> payments from before this list
    for p in await tx.session.execute(select(payments_t).order_by(payments_t.c.id)):
        recorded[p.charge_id].append(p)

    today = clock.school_today()
    for r, line in zip(rows, out, strict=True):
        if r.row not in families:
            continue
        line["parent"] = parents[families[r.row][0]]
        if not r.paid:
            line["status"] = "unpaid"
            if r.paid is None and r.amount_cents:
                line["detail"] = "There's an amount, but Paid is empty, so nothing is recorded."
            continue
        try:
            charge = await _bill(tx, *families[r.row], r.period, default)
            line["label"] = charge.label
            _, paid = await tuition._require_charge(tx, charge.id)
            balance = charge.amount_cents - paid
            amount = r.amount_cents or balance
            method = r.method or PaymentMethod.OTHER
            line |= {"amount_cents": amount or None, "method": method, "paid_on": r.paid_on or today}
            before = [
                p
                for p in recorded[charge.id]
                if p.amount_cents == amount and p.method == method and r.paid_on in (None, p.paid_on)
            ]
            if balance == 0 and r.amount_cents and not before:
                money = f"${amount / 100:,.2f}"
                raise ProblemError(f"{charge.label} is already paid in full, so this {money} isn't recorded.")
            if before or balance == 0:
                if before:
                    recorded[charge.id].remove(before[0])
                    line["paid_on"] = before[0].paid_on
                line |= {
                    "status": "already",
                    "detail": line["detail"]
                    or ("This payment is already there." if before else f"{charge.label} is already paid in full."),
                }
                continue
            values = {"amount_cents": amount, "method": method, "paid_on": r.paid_on or today, "note": r.note or None}
            await tuition.record_payment(tx, actor, charge.id, values)
            line["status"] = "recorded"
            if r.method is None:
                line["detail"] = line["detail"] or "No method given, so it's saved as Other."
        except (ProblemError, DomainError) as exc:
            line["detail"] = getattr(exc, "message", None) or str(exc)
    done = [x for x in out if x["status"] == "recorded"]
    total = sum(x["amount_cents"] for x in done)
    tx.audit(actor, "payments.imported", "import", None, rows=len(out), recorded=len(done), amount_cents=total)
    return {"rows": out, "recorded": len(done), "recorded_cents": total}
