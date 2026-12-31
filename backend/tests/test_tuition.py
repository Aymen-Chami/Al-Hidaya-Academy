"""Tuition: what's charged, what's paid, and when parents are reminded."""

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import update

from app.models import charges_t
from app.models.enums import Role, TuitionPlan
from app.services.engine import enrollments, people, tuition
from app.services.engine.payment_import import import_payments
from app.services.engine.tuition import fee_for
from app.services.engine.tx import engine_tx
from app.services.notify.scheduled import run_scheduled
from app.services.payments_xlsx import PaymentRow
from tests import factories as f

V1 = "/api/v1"
FEES = {
    "monthly_cents": 5000,
    "quarterly_cents": 14000,
    "sibling_discount_percent": 20,
    "due_day": 5,
    "first_month": "2026-09-01",
    "last_month": "2027-06-01",
    "remind_days_before": 3,
    "remind_days_before_quarterly": 3,
    "reminders_on": True,
    "instructions": "Zelle to office@example.com",
}


@pytest.fixture
def at(frozen_clock):
    def move(*ymd, hour=20):  # 20:00 UTC is midday at the school
        frozen_clock.now = datetime(*ymd, hour, tzinfo=UTC)

    move(2026, 10, 1)
    return move


async def approved_family(principal, children=1):
    fam, kids = await f.create_family(children)
    for kid in kids:
        enrollment = await f.sign_up(fam, kid, await f.create_class())
        async with engine_tx() as tx:
            await enrollments.approve(tx, f.actor(principal), enrollment)
    return fam


async def start(app, children=1, **changes):
    principal = await f.create_user(Role.PRINCIPAL)
    fam = await approved_family(principal, children)
    async with await f.login(app, principal) as c:
        r = await c.put(f"{V1}/tuition/settings", json={**FEES, **changes})
        assert r.status_code == 204, r.text
    return principal, fam


async def charges_of(app, fam):
    async with await f.login(app, fam) as c:
        return list(reversed((await c.get(f"{V1}/me/payments")).json()["charges"]))


async def pay(app, principal, charge, cents, method="zelle", paid_on="2026-10-01"):
    async with await f.login(app, principal) as c:
        body = {"amount_cents": cents, "method": method, "paid_on": paid_on}
        return await c.post(f"{V1}/tuition/charges/{charge['id']}/payments", json=body)


async def set_plan(principal, fam, plan):
    async with engine_tx() as tx:
        await tuition.set_plan(tx, f.actor(principal), fam.id, plan)


def test_sibling_discount_applies_after_the_first_child():
    assert [fee_for(n, 5000, 20) for n in range(4)] == [0, 5000, 9000, 13000]


def test_children_can_be_free_from_the_fourth_on():
    assert [fee_for(n, 10500, 10, 4) for n in range(1, 6)] == [10500, 19950, 29400, 29400, 29400]
    assert [fee_for(n, 28500, 10, 4) for n in range(1, 6)] == [28500, 54150, 79800, 79800, 79800]


async def test_monthly_family_is_charged_and_pays_in_parts(app, at):
    principal, fam = await start(app, children=2)
    (charge,) = await charges_of(app, fam)
    assert (charge["label"], charge["amount_cents"], charge["due_date"]) == ("October 2026", 9000, "2026-10-05")
    assert charge["status"] == "due"
    assert (await pay(app, principal, charge, 4000, "cash")).status_code == 201
    assert (await charges_of(app, fam))[0]["status"] == "partial"
    assert (await pay(app, principal, charge, 5001)).json()["error"]["code"] == "MORE_THAN_OWED"
    await pay(app, principal, charge, 5000, "check")
    (charge,) = await charges_of(app, fam)
    assert (charge["status"], charge["balance_cents"], len(charge["payments"])) == ("paid", 0, 2)
    async with await f.login(app, principal) as c:
        await c.delete(f"{V1}/tuition/payments/{charge['payments'][1]['id']}")
    assert (await charges_of(app, fam))[0]["balance_cents"] == 5000


async def test_next_month_appears_two_weeks_before_it_is_due_and_only_once(app, at):
    _, fam = await start(app)
    at(2026, 10, 21)
    await run_scheduled()
    assert len(await charges_of(app, fam)) == 1
    at(2026, 10, 22)
    for _ in range(2):
        await run_scheduled()
    assert [c["label"] for c in await charges_of(app, fam)] == ["October 2026", "November 2026"]


async def test_quarterly_family_gets_one_charge_for_the_quarter(app, at):
    principal, fam = await start(app)
    await set_plan(principal, fam, TuitionPlan.QUARTERLY)
    (charge,) = await charges_of(app, fam)
    assert (charge["label"], charge["amount_cents"]) == ("First quarter (Sep to Dec 2026)", 14000)
    at(2026, 12, 22)
    await run_scheduled()
    assert [c["label"][:14] for c in await charges_of(app, fam)] == ["First quarter ", "Second quarter"]


async def test_switching_plans_after_paying_waits_for_the_next_quarter(app, at):
    principal, fam = await start(app)
    (october,) = await charges_of(app, fam)
    await pay(app, principal, october, 5000)
    await set_plan(principal, fam, TuitionPlan.QUARTERLY)
    at(2026, 11, 25)
    await run_scheduled()
    assert [c["label"] for c in await charges_of(app, fam)] == ["October 2026", "November 2026", "December 2026"]
    at(2026, 12, 28)
    await run_scheduled()
    assert (await charges_of(app, fam))[-1]["label"] == "Second quarter (Jan to Mar 2027)"


async def test_new_fees_reprice_only_untouched_charges(app, at):
    principal, edited = await start(app)
    untouched, paid = await approved_family(principal), await approved_family(principal)
    async with engine_tx() as tx:
        await tuition.sync_charges(tx)
    (charge,) = await charges_of(app, edited)
    async with await f.login(app, principal) as c:
        await c.patch(f"{V1}/tuition/charges/{charge['id']}", json={"amount_cents": 0})
        await pay(app, principal, (await charges_of(app, paid))[0], 100)
        await c.put(f"{V1}/tuition/settings", json={**FEES, "monthly_cents": 6000})
    amounts = [(await charges_of(app, x))[0]["amount_cents"] for x in (edited, untouched, paid)]
    assert amounts == [0, 6000, 5000]
    assert (await charges_of(app, edited))[0]["status"] == "waived"


async def test_late_joiner_pays_from_their_month_with_a_week_to_pay(app, at):
    principal, _ = await start(app)
    at(2026, 11, 21)
    fam = await approved_family(principal)
    async with engine_tx() as tx:
        await tuition.sync_charges(tx)
    first, second = await charges_of(app, fam)
    assert (first["label"], first["due_date"], second["label"]) == ("November 2026", "2026-11-28", "December 2026")


async def reminders_on(at, *day, hour=20):
    at(*day, hour=hour)
    before = len(await f.outbox("payment_reminder"))
    for _ in range(2):  # running twice never sends twice
        await run_scheduled()
    return len(await f.outbox("payment_reminder")) - before


async def test_reminders_repeat_every_two_days_from_the_due_date_until_paid(app, at):
    principal, fam = await start(app)
    got = [await reminders_on(at, 2026, 10, d) for d in range(1, 11)]
    #      1  2  3  4  5  6  7  8  9  10
    assert got == [0, 1, 0, 0, 1, 0, 1, 0, 1, 0]
    mail = await f.outbox("payment_reminder")
    assert [m["params"]["due_now"] for m in mail] == [False, True, True, True]
    assert {m["to_email"] for m in mail} == {fam.email} and mail[0]["params"]["total"] == "$50.00"

    (october,) = await charges_of(app, fam)
    await pay(app, principal, october, 2000)  # part paid: keep going, for what's left
    assert await reminders_on(at, 2026, 10, 11) == 1
    assert (await f.outbox("payment_reminder"))[-1]["params"]["total"] == "$30.00"
    await pay(app, principal, october, 3000)
    assert [await reminders_on(at, 2026, 10, d) for d in (13, 15, 17)] == [0, 0, 0]


async def test_the_chart_counts_each_charge_in_the_month_it_is_due(app, at):
    principal, fam = await start(app)
    (october,) = await charges_of(app, fam)
    await pay(app, principal, october, 2000)
    async with await f.login(app, principal) as c:
        got = (await c.get(f"{V1}/admin/insights")).json()["tuition"]
    assert got == [{"month": october["due_date"][:8] + "01", "billed_cents": 5000, "paid_cents": 2000}]


async def test_overdue_families_are_counted_for_the_principal(app, at):
    principal, fam = await start(app)

    async def overdue(user):
        async with await f.login(app, user) as c:
            return (await c.get(f"{V1}/me/alerts")).json()["overdue"]

    assert await overdue(principal) == 0  # billed, not due yet
    at(2026, 11, 20)
    assert [await overdue(u) for u in (principal, fam)] == [1, 0]
    for charge in await charges_of(app, fam):
        await pay(app, principal, charge, 5000)
    assert await overdue(principal) == 0


async def test_quarterly_families_can_be_reminded_earlier_than_monthly_ones(app, at):
    principal, monthly = await start(app, remind_days_before_quarterly=10)
    quarterly = await approved_family(principal)
    await set_plan(principal, quarterly, TuitionPlan.QUARTERLY)
    at(2026, 12, 25)
    async with engine_tx() as tx:
        await tuition.sync_charges(tx)  # adds November, December and January
    for fam in (monthly, quarterly):  # settle this quarter, so only January is left
        for charge in await charges_of(app, fam):
            if charge["due_date"] != "2027-01-05":
                await pay(app, principal, charge, charge["amount_cents"], paid_on="2026-12-20")

    async def reminded(day):
        before = len(await f.outbox("payment_reminder"))
        at(*day)
        await run_scheduled()
        return [m["to_email"] for m in (await f.outbox("payment_reminder"))[before:]]

    assert await reminded((2026, 12, 25)) == []  # January 5 is 11 days away
    assert await reminded((2026, 12, 26)) == [quarterly.email]
    assert await reminded((2027, 1, 1)) == []
    assert await reminded((2027, 1, 2)) == [monthly.email]
    assert set(await reminded((2027, 1, 5))) == {monthly.email, quarterly.email}


async def test_reminders_wait_for_the_morning_and_stop_when_turned_off(app, at):
    principal, _ = await start(app)
    assert await reminders_on(at, 2026, 10, 5, hour=14) == 0  # 7 am at the school
    assert await reminders_on(at, 2026, 10, 5, hour=17) == 1
    async with await f.login(app, principal) as c:
        await c.put(f"{V1}/tuition/settings", json={**FEES, "reminders_on": False})
    assert await reminders_on(at, 2026, 10, 7) == 0


async def test_several_unpaid_months_share_one_email(app, at):
    await start(app)
    for d in range(5, 32):
        await reminders_on(at, 2026, 10, d)
    await reminders_on(at, 2026, 11, 4)
    assert await reminders_on(at, 2026, 11, 5) == 1
    last = (await f.outbox("payment_reminder"))[-1]["params"]
    assert [c["label"] for c in last["charges"]] == ["October 2026", "November 2026"] and last["total"] == "$100.00"
    assert [await reminders_on(at, 2026, 11, d) for d in (6, 7)] == [0, 1]


async def test_months_added_late_give_the_principal_a_week_before_reminders(app, at):
    principal = await f.create_user(Role.PRINCIPAL)
    await approved_family(principal)
    at(2026, 11, 10)  # fees set up only now: October is already past due
    async with await f.login(app, principal) as c:
        await c.put(f"{V1}/tuition/settings", json=FEES)
    due_now = []
    for d in range(10, 19):
        await reminders_on(at, 2026, 11, d)
        due_now.append(sum(m["params"]["due_now"] for m in await f.outbox("payment_reminder")))
    assert due_now == [0, 0, 0, 0, 0, 0, 0, 1, 1]


async def test_reports_split_paid_and_unpaid_by_month_and_quarter(app, at):
    principal, monthly = await start(app)
    quarterly = await approved_family(principal)
    await set_plan(principal, quarterly, TuitionPlan.QUARTERLY)
    await pay(app, principal, (await charges_of(app, quarterly))[0], 14000, "paypal")
    at(2026, 10, 30)
    await run_scheduled()
    async with await f.login(app, principal) as c:
        month = (await c.get(f"{V1}/tuition/report", params={"by": "month", "day": "2026-10-15"})).json()
        quarter = (await c.get(f"{V1}/tuition/report", params={"by": "quarter", "day": "2026-10-15"})).json()
        pdf = await c.get(f"{V1}/tuition/report.pdf", params={"by": "quarter", "day": "2026-10-15"})
    assert {x["family"]["id"]: x["status"] for x in month["charges"]} == {monthly.id: "overdue", quarterly.id: "paid"}
    assert (month["billed_cents"], month["paid_cents"], month["balance_cents"]) == (19000, 14000, 5000)
    assert quarter["billed_cents"] == 14000 + 2 * 5000 and quarter["by_method"] == {"paypal": 14000}
    assert pdf.content.startswith(b"%PDF")


async def test_payments_survive_the_yearly_reset_and_billing_stops(app, at):
    principal, fam = await start(app)
    await pay(app, principal, (await charges_of(app, fam))[0], 5000)
    async with await f.login(app, principal) as c:
        assert (await c.post(f"{V1}/admin/year-reset", json={"confirm": True})).status_code == 201
    at(2026, 11, 1)
    await run_scheduled()
    assert [c["status"] for c in await charges_of(app, fam)] == ["paid"]


async def test_no_fees_no_charges(app, at):
    principal = await f.create_user(Role.PRINCIPAL)
    fam = await approved_family(principal)
    await run_scheduled()
    assert await charges_of(app, fam) == []
    async with await f.login(app, principal) as c:
        assert (await c.get(f"{V1}/tuition/settings")).json() is None
        bad = {**FEES, "last_month": date(2025, 1, 1).isoformat()}
        assert (await c.put(f"{V1}/tuition/settings", json=bad)).status_code == 422


async def save_fees(app, principal, **changes):
    async with await f.login(app, principal) as c:
        assert (await c.put(f"{V1}/tuition/settings", json={**FEES, **changes})).status_code == 204


async def notice(app, fam, charge):
    async with await f.login(app, fam) as c:
        body = {"amount_cents": charge["amount_cents"], "method": "zelle", "sent_on": "2026-10-01"}
        r = await c.put(f"{V1}/me/payments/{charge['id']}/notice", json=body)
        assert r.is_success, r.text


async def test_a_new_due_day_moves_bills_that_are_not_due_yet(app, at):
    principal, fam = await start(app)
    at(2026, 10, 28)
    await run_scheduled()
    dues = [c["due_date"] for c in await charges_of(app, fam)]
    assert dues == ["2026-10-05", "2026-11-05"]
    await save_fees(app, principal, due_day=15)
    assert [c["due_date"] for c in await charges_of(app, fam)] == ["2026-10-05", "2026-11-15"]
    await save_fees(app, principal, due_day=1)
    assert (await charges_of(app, fam))[-1]["due_date"] == "2026-11-01"


async def test_a_late_joiners_first_week_survives_other_changes(app, at):
    at(2026, 10, 20)
    principal, fam = await start(app)
    assert (await charges_of(app, fam))[0]["due_date"] == "2026-10-27"
    await save_fees(app, principal, monthly_cents=6000)
    first = (await charges_of(app, fam))[0]
    assert (first["due_date"], first["amount_cents"]) == ("2026-10-27", 6000)


async def test_fewer_billed_months_take_back_bills_that_are_not_due_yet(app, at):
    principal, fam = await start(app)
    at(2026, 10, 28)
    await run_scheduled()
    await save_fees(app, principal, last_month="2026-10-01")
    assert [c["label"] for c in await charges_of(app, fam)] == ["October 2026"]


async def test_moving_the_first_month_never_bills_a_quarter_twice(app, at):
    principal, fam = await start(app)
    await set_plan(principal, fam, TuitionPlan.QUARTERLY)
    at(2026, 12, 28)
    await run_scheduled()
    winter = next(c for c in await charges_of(app, fam) if c["due_date"] == "2027-01-05")
    await pay(app, principal, winter, 14000, paid_on="2026-12-28")
    await save_fees(app, principal, first_month="2027-02-01")
    at(2027, 1, 30)
    await run_scheduled()
    assert [c["id"] for c in await charges_of(app, fam) if c["due_date"] >= "2027"] == [winter["id"]]


async def test_a_payment_a_parent_reported_is_never_lost_or_changed(app, at):
    principal, fam = await start(app)
    at(2026, 10, 28)
    await run_scheduled()
    november = (await charges_of(app, fam))[-1]
    await notice(app, fam, november)
    async with await f.login(app, fam) as c:
        before = (await c.get(f"{V1}/me/alerts")).json()["payments"]
    await save_fees(app, principal, monthly_cents=4000, due_day=9, last_month="2026-10-01")
    async with await f.login(app, principal) as c:  # leaves the school
        for cls in (await c.get(f"{V1}/admin/classes")).json():
            for s in cls["roster"]:
                assert (await c.delete(f"{V1}/admin/enrollments/{s['enrollment_id']}")).is_success
    await run_scheduled()
    kept = (await charges_of(app, fam))[-1]
    assert (kept["id"], kept["amount_cents"], kept["due_date"]) == (november["id"], 5000, "2026-11-05")
    assert kept["notice"] and before == 1  # October is still owed; November waits for the Principal


HANDBOOK = {"monthly_cents": 10500, "quarterly_cents": 28500, "sibling_discount_percent": 10, "due_day": 1}


async def children_of(app, principal, fam):
    async with await f.login(app, principal) as c:
        families = (await c.get(f"{V1}/tuition/families")).json()["families"]
    return next(x for x in families if x["id"] == fam.id)["children"]


async def child_plan(app, principal, child, plan):
    async with await f.login(app, principal) as c:
        r = await c.put(f"{V1}/tuition/students/{child['id']}/plan", json={"plan": plan})
        assert r.status_code == 204, r.text


def short(charges):
    return [(c["plan"], c["label"].split(" (")[0], c["children"], c["amount_cents"]) for c in charges]


async def test_one_family_with_one_child_monthly_and_one_quarterly(app, at):
    at(2026, 12, 31)
    principal, fam = await start(app, children=2, **HANDBOOK, first_month="2027-01-01")
    await set_plan(principal, fam, TuitionPlan.QUARTERLY)
    assert short(await charges_of(app, fam)) == [("quarterly", "Second quarter", 2, 54150)]
    first, second = await children_of(app, principal, fam)
    await child_plan(app, principal, second, "monthly")
    bills = sorted(short(await charges_of(app, fam)))
    assert bills == [("monthly", "January 2027", 1, 9450), ("quarterly", "Second quarter", 1, 28500)]
    await run_scheduled()
    await run_scheduled()
    assert sorted(short(await charges_of(app, fam))) == bills
    at(2027, 1, 20)
    await run_scheduled()
    assert sorted(short(await charges_of(app, fam)))[0] == ("monthly", "February 2027", 1, 9450)
    # Discounts follow the order the children were added, whoever pays how.
    await child_plan(app, principal, second, "quarterly")
    await child_plan(app, principal, first, "monthly")
    got = sorted(short(await charges_of(app, fam)))
    assert got[-1] == ("quarterly", "Second quarter", 1, 25650) and {c[3] for c in got[:-1]} == {10500}


async def test_a_paid_quarter_finishes_before_one_childs_plan_changes(app, at):
    at(2026, 12, 31)
    principal, fam = await start(app, children=2, **HANDBOOK, first_month="2027-01-01")
    await set_plan(principal, fam, TuitionPlan.QUARTERLY)
    (winter,) = await charges_of(app, fam)
    await pay(app, principal, winter, 100, paid_on="2026-12-31")
    _, second = await children_of(app, principal, fam)
    await child_plan(app, principal, second, "monthly")
    for day in ((2026, 12, 31), (2027, 2, 20)):
        at(*day)
        await run_scheduled()
        assert short(await charges_of(app, fam)) == [("quarterly", "Second quarter", 2, 54150)]
    assert [c["plan_starts"] for c in await children_of(app, principal, fam)] == [None, "2027-04-01"]
    at(2027, 3, 20)
    await run_scheduled()
    spring = sorted(short(await charges_of(app, fam)))
    assert spring == [
        ("monthly", "April 2027", 1, 9450),
        ("quarterly", "Second quarter", 2, 54150),
        ("quarterly", "Third quarter", 1, 28500),
    ]


async def test_two_bills_are_paid_and_reminded_separately(app, at):
    at(2026, 12, 31)
    principal, fam = await start(app, children=2, **HANDBOOK, first_month="2027-01-01")
    first, second = await children_of(app, principal, fam)
    await child_plan(app, principal, first, "quarterly")
    monthly, _ = sorted(await charges_of(app, fam), key=lambda c: c["plan"])
    assert monthly["child_names"] == f"{second['first_name']} {second['last_name']}"
    await pay(app, principal, monthly, 9450, paid_on="2026-12-31")
    assert await reminders_on(at, 2027, 1, 1) == 1
    [line] = (await f.outbox("payment_reminder"))[-1]["params"]["charges"]
    assert line["amount"] == "$285.00" and first["last_name"] in line["label"]
    async with await f.login(app, principal) as c:
        report = (await c.get(f"{V1}/tuition/report", params={"day": "2027-01-01"})).json()
        assert (await c.get(f"{V1}/tuition/report.pdf", params={"day": "2027-01-01"})).content[:4] == b"%PDF"
    assert sorted(c["status"] for c in report["charges"]) == ["due", "paid"]


async def test_a_free_child_gets_no_bill_of_its_own(app, at):
    principal, fam = await start(app, children=4, **HANDBOOK, free_from_child=4)
    (charge,) = await charges_of(app, fam)
    assert (charge["amount_cents"], charge["discount_cents"], charge["children"]) == (29400, 12600, 4)
    await child_plan(app, principal, (await children_of(app, principal, fam))[3], "quarterly")
    assert short(await charges_of(app, fam)) == [("monthly", "October 2026", 3, 29400)]


async def test_the_preview_counts_bills_and_changes_nothing(app, at):
    principal, fam = await start(app, children=4)
    paid = await approved_family(principal, 4)
    async with engine_tx() as tx:
        await tuition.sync_charges(tx)
    await pay(app, principal, (await charges_of(app, paid))[0], 100)
    async with await f.login(app, principal) as c:
        r = await c.post(f"{V1}/tuition/settings/preview", json={**FEES, "free_from_child": 4})
        assert (await c.get(f"{V1}/tuition/settings")).json()["free_from_child"] is None
        assert (await c.put(f"{V1}/tuition/settings", json={**FEES, "free_from_child": 1})).status_code == 422
    assert r.json() == {"added": 0, "changed": 1, "removed": 0, "before_cents": 34000, "after_cents": 30000}
    assert (await charges_of(app, fam))[0]["amount_cents"] == 17000
    await save_fees(app, principal, free_from_child=4)
    assert [(await charges_of(app, x))[0]["amount_cents"] for x in (fam, paid)] == [13000, 17000]


async def test_bills_from_before_the_upgrade_cover_the_whole_family(app, at):
    principal, fam = await start(app, children=2)
    (october,) = await charges_of(app, fam)
    await pay(app, principal, october, 9000)
    async with engine_tx() as tx:
        await tx.session.execute(update(charges_t).values(child_ids=None, full_cents=None))
    await child_plan(app, principal, (await children_of(app, principal, fam))[0], "quarterly")
    at(2026, 10, 25)
    await run_scheduled()
    assert short(await charges_of(app, fam)) == [
        ("monthly", "October 2026", 2, 9000),
        ("monthly", "November 2026", 2, 9000),
    ]


async def test_switching_later_never_bills_a_finished_quarter(app, at):
    principal, fam = await start(app)
    await set_plan(principal, fam, TuitionPlan.QUARTERLY)
    await pay(app, principal, (await charges_of(app, fam))[0], 14000)
    at(2026, 11, 1)
    async with engine_tx() as tx:
        kid = await people.create_student(tx, f.actor(fam), family_id=fam.id, first_name="New", last_name="Child")
    enrollment = await f.sign_up(fam, kid, await f.create_class())
    async with engine_tx() as tx:
        await enrollments.approve(tx, f.actor(principal), enrollment)
    at(2027, 1, 2)
    await run_scheduled()
    await child_plan(app, principal, {"id": kid}, "monthly")
    first, *rest = await charges_of(app, fam)
    assert first["children"] == 1  # the fall quarter stays as it was paid
    assert sorted(short(rest)) == [("monthly", "January 2027", 1, 4000), ("quarterly", "Second quarter", 1, 14000)]


async def test_excel_can_set_a_plan_for_one_child_and_pay_its_own_bill(app, at):
    principal, fam = await start(app, children=2)
    first, second = await children_of(app, principal, fam)
    names = [f"{k['first_name']} {k['last_name']}" for k in (first, second)]
    rows = [
        PaymentRow(n, name, None, "", "", None, None, plan, None, True, None, None, None, "", None)
        for n, (name, plan) in enumerate(zip(names, (TuitionPlan.QUARTERLY, TuitionPlan.MONTHLY), strict=True), 2)
    ]
    async with engine_tx() as tx:
        result = await import_payments(tx, f.actor(principal), rows, date(2026, 10, 1))
    assert [(r["status"], r["amount_cents"], r["plan"]) for r in result["rows"]] == [
        ("recorded", 14000, "quarterly"),
        ("recorded", 4000, None),
    ]
    async with await f.login(app, principal) as c:
        assert (await c.get(f"{V1}/tuition/payments.xlsx", params={"day": "2026-10-01"})).is_success


async def test_a_reported_payment_shows_whatever_month_is_open(app, at):
    principal, fam = await start(app)
    (october,) = await charges_of(app, fam)
    await notice(app, fam, october)
    async with await f.login(app, principal) as c:
        got = {
            day: (await c.get(f"{V1}/tuition/report", params={"day": day})).json()
            for day in ("2026-10-01", "2027-03-01")
        }
    shown = {
        day: ([c["id"] for c in r["charges"]], [c["id"] for c in r["reported_elsewhere"]]) for day, r in got.items()
    }
    assert shown == {"2026-10-01": ([october["id"]], []), "2027-03-01": ([], [october["id"]])}
