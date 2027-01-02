"""Reported absences, the calendar, homework, "I sent a payment", volunteering, and the reports."""

import io
from datetime import UTC, date, datetime

import pytest
from pypdf import PdfReader
from sqlalchemy import select, update

from app.db.session import get_db
from app.models import attendance_t, enrollment_changes_t, users_t
from app.models.enums import Period, Role
from app.services.calendar_ics import render_ics
from app.services.engine import enrollments, people
from app.services.engine.enrollment_log import record_changes
from app.services.engine.tx import engine_tx
from app.services.notify.scheduled import run_scheduled
from tests import factories as f
from tests.test_tuition import FEES

V1 = "/api/v1"
SUNDAYS = ["2026-10-04", "2026-10-11", "2026-10-18", "2026-10-25"]


@pytest.fixture
def at(frozen_clock):
    def move(*ymd, hour=20):  # 20:00 UTC is midday at the school
        frozen_clock.now = datetime(*ymd, hour, tzinfo=UTC)

    move(2026, 10, 1)
    return move


async def school(children=1, classes=1):
    """A principal, a teacher per class, and a family whose children are approved in every class."""
    principal = await f.create_user(Role.PRINCIPAL)
    fam, kids = await f.create_family(children)
    made = []
    for period in list(f.Period)[:classes]:
        teacher = await f.create_user(Role.TEACHER)
        cls = await f.create_class(teacher=teacher, period=period)
        for kid in kids:
            enrollment = await f.sign_up(fam, kid, cls)
            async with engine_tx() as tx:
                await enrollments.approve(tx, f.actor(principal), enrollment)
        made.append((cls, teacher))
    return principal, fam, kids, made


async def marks():
    async with get_db().sessionmaker() as session:
        rows = await session.execute(select(attendance_t).order_by(attendance_t.c.class_id))
        return [(r.day.isoformat(), r.status.value, r.note) for r in rows]


async def mark(app, user, cls, day, **statuses):
    async with await f.login(app, user) as c:
        body = {"marks": [{"student_id": int(k[1:]), "status": v} for k, v in statuses.items()]}
        r = await c.put(f"{V1}/attendance/classes/{cls}/days/{day}", json=body)
        assert r.status_code == 204, r.text


# ---------------------------------------------------------------- absences


async def test_a_reported_absence_is_marked_in_every_class_that_day(app, at):
    _, fam, (kid,), classes = await school(classes=2)
    other_teacher = await f.create_user(Role.TEACHER)
    report = {"student_id": kid, "day": SUNDAYS[0], "note": "Travel"}
    async with await f.login(app, fam) as c:
        assert (await c.post(f"{V1}/me/absences", json=report)).status_code == 204
        assert await marks() == []  # not before the day
        (mine,) = (await c.get(f"{V1}/me/absences")).json()
        assert mine["can_cancel"]
        for teacher, seen in ((classes[0][1], 1), (other_teacher, 0)):
            async with await f.login(app, teacher) as t:
                assert len((await t.get(f"{V1}/absences")).json()) == seen
        at(2026, 10, 4, hour=15)
        await run_scheduled()
        assert await marks() == [(SUNDAYS[0], "other", "Travel")] * 2
        assert (await c.delete(f"{V1}/me/absences/{mine['id']}")).json()["error"]["code"] == "ALREADY_MARKED"
    # The child came after all: the teacher's change stays, and nobody is told they were absent.
    await mark(app, classes[0][1], classes[0][0], SUNDAYS[0], **{f"s{kid}": "on_time"})
    await run_scheduled()
    assert [m[1] for m in await marks()] == ["on_time", "other"]
    at(2026, 10, 4, hour=23)
    await run_scheduled()
    assert await f.outbox("absence_alert") == []


async def test_absences_belong_to_the_childs_family(app, at):
    _, fam, (kid,), _ = await school()
    stranger = await f.create_user()
    report = {"student_id": kid, "day": SUNDAYS[0], "note": "Sick"}
    async with await f.login(app, stranger) as c, await f.login(app, fam) as mine:
        assert (await c.post(f"{V1}/me/absences", json=report)).status_code == 404
        assert (await mine.post(f"{V1}/me/absences", json={**report, "day": "2026-09-27"})).status_code == 422
        await mine.post(f"{V1}/me/absences", json=report)
        await mine.post(f"{V1}/me/absences", json={**report, "note": "Travel"})  # changes the reason
        (row,) = (await mine.get(f"{V1}/me/absences")).json()
        assert row["note"] == "Travel" and (await c.get(f"{V1}/me/absences")).json() == []
        assert (await c.delete(f"{V1}/me/absences/{row['id']}")).status_code == 404
        assert (await mine.delete(f"{V1}/me/absences/{row['id']}")).status_code == 204
    at(2026, 10, 4)
    await run_scheduled()
    assert await marks() == []


# ---------------------------------------------------------------- calendar


async def test_class_sundays_skip_the_days_without_class(app, at):
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, principal) as c, f.make_client(app) as visitor:
        dates = {"first_day": "2026-10-01", "last_day": "2026-10-31"}
        assert (await c.put(f"{V1}/calendar/dates", json=dates)).status_code == 204
        event = {"kind": "no_class", "title": "Fall break", "first_day": "2026-10-10", "last_day": "2026-10-12"}
        made = await c.post(f"{V1}/calendar/events", json=event)
        got = (await visitor.get(f"{V1}/calendar")).json()
        assert got["class_days"] == [SUNDAYS[0], *SUNDAYS[2:]] and len(got["events"]) == 1
        ics = (await visitor.get(f"{V1}/calendar.ics")).text
        assert ics.count("BEGIN:VEVENT") == 4 and "DTEND;VALUE=DATE:20261013" in ics
        backwards = {**event, "last_day": "2026-10-01"}
        assert (await c.post(f"{V1}/calendar/events", json=backwards)).status_code == 422
        assert (await c.delete(f"{V1}/calendar/events/{made.json()['id']}")).status_code == 204
        # The front page text and the dates are saved separately.
        await c.put(f"{V1}/school-info", json={"class_times": "10 to 1", "address": "", "contact": ""})
        assert len((await visitor.get(f"{V1}/calendar")).json()["class_days"]) == 4


async def test_a_day_off_stops_attendance_newsletters_and_absences(app, at):
    principal, fam, (kid,), [(cls, teacher)] = await school()
    at(2026, 10, 2)
    async with await f.login(app, fam) as c:
        body = {"student_id": kid, "day": SUNDAYS[1], "note": "Travel"}
        assert (await c.post(f"{V1}/me/absences", json=body)).is_success
    async with await f.login(app, principal) as c:
        await c.put(f"{V1}/calendar/dates", json={"first_day": "2026-10-01", "last_day": "2026-10-31"})
        assert len((await c.get(f"{V1}/absences")).json()) == 1
        event = {"kind": "no_class", "title": "Fall break", "first_day": "2026-10-10", "last_day": "2026-10-12"}
        assert (await c.post(f"{V1}/calendar/events", json={**event, "announce": True})).status_code == 201
        assert (await c.get(f"{V1}/absences")).json() == []
        [post] = (await c.get(f"{V1}/announcements")).json()
        assert post["title"] == "No class: Fall break"
        assert post["body"] == (
            "There is no class from Saturday, October 10, 2026 to Monday, October 12, 2026. "
            "The next class is on Sunday, October 18, 2026."
        )
    assert {m["to_email"] for m in await f.outbox("announcement")} == {fam.email, teacher.email, principal.email}

    at(2026, 10, 11)
    await run_scheduled()
    assert await marks() == []  # the reported absence isn't marked
    async with await f.login(app, fam) as c:
        r = await c.post(f"{V1}/me/absences", json=body)
        assert r.json()["error"]["code"] == "NO_CLASS"
    async with await f.login(app, teacher) as c:
        url = f"{V1}/attendance/classes/{cls}/days/{SUNDAYS[1]}"
        r = await c.put(url, json={"marks": [{"student_id": kid, "status": "absent"}]})
        assert r.json()["error"]["code"] == "NO_CLASS" and "Fall break" in r.json()["error"]["message"]
        assert (await c.put(url, json={"marks": [{"student_id": kid, "status": None}]})).status_code == 204


async def test_closing_a_day_with_attendance_asks_first_and_then_clears_it(app, at):
    principal, _, (kid,), [(cls, teacher)] = await school()
    at(2026, 10, 4)
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{kid}": "absent"})
    async with await f.login(app, teacher) as t, await f.login(app, principal) as c:
        assert (await t.get(f"{V1}/me/alerts")).json()["newsletters"] == 1
        event = {"kind": "no_class", "title": "Snow", "first_day": SUNDAYS[0], "last_day": SUNDAYS[0]}
        r = await c.post(f"{V1}/calendar/events", json=event)
        error = r.json()["error"]
        assert (error["code"], error["details"]["marks"]) == ("MARKS_EXIST", 1) and "October 4" in error["message"]
        assert (await c.get(f"{V1}/calendar")).json()["events"] == [] and len(await marks()) == 1
        # An exam that day is no problem, but turning it into a day off asks too.
        exam = await c.post(f"{V1}/calendar/events", json={**event, "kind": "exam"})
        url = f"{V1}/calendar/events/{exam.json()['id']}"
        assert (await c.put(url, json=event)).json()["error"]["code"] == "MARKS_EXIST"
        assert (await c.put(url, json={**event, "clear_marks": True})).status_code == 204
        assert await marks() == []
        assert (await t.get(f"{V1}/me/alerts")).json()["newsletters"] == 0
    at(2026, 10, 4, hour=21)
    await run_scheduled()
    assert await f.outbox("absence_alert") == []  # nobody is told their child missed a snow day
    assert await f.outbox("announcement") == []  # only when asked


async def test_a_new_school_year_starts_without_last_years_news_and_joiners(app, at):
    principal, fam, (kid,), [(cls, teacher)] = await school()
    at(2026, 10, 4)
    await run_scheduled()
    async with await f.login(app, teacher) as c:
        body = {"covered": "Last year", "homework": "Read"}
        assert (await c.put(f"{V1}/newsletters/{cls}/{SUNDAYS[0]}", json=body)).is_success
    at(2026, 10, 6)
    async with await f.login(app, fam) as c:
        assert len((await c.get(f"{V1}/me/newsletters")).json()) == len((await c.get(f"{V1}/me/homework")).json()) == 1
    at(2026, 10, 7)
    async with await f.login(app, principal) as c:
        assert (await c.post(f"{V1}/admin/year-reset", json={"confirm": True})).status_code == 201
        assert (await c.post(f"{V1}/admin/classes/{cls}/enrollments", json={"student_id": kid})).is_success
    async with engine_tx() as tx:
        await record_changes(tx)
    async with get_db().sessionmaker() as session:
        rows = (await session.execute(select(enrollment_changes_t).order_by(enrollment_changes_t.c.id))).all()
    assert [(r.joined, r.counted) for r in rows][-2:] == [(False, False), (True, False)]  # not "new"
    async with await f.login(app, fam) as c:
        assert (await c.get(f"{V1}/me/newsletters")).json() == (await c.get(f"{V1}/me/homework")).json() == []


async def test_deactivated_families_are_not_emailed_about_their_children(app, at):
    principal, fam, _, [(cls, _)] = await school()
    async with await f.login(app, principal) as c:
        assert (await c.patch(f"{V1}/admin/users/{fam.id}", json={"is_active": False})).is_success
        before = len(await f.outbox())
        assert (await c.delete(f"{V1}/admin/classes/{cls}")).is_success
    assert len(await f.outbox()) == before


def test_calendar_text_is_escaped_and_folded():
    day = date(2026, 10, 4)
    entry = {
        "uid": "1",
        "title": "Eid; fun, food\\",
        "first_day": day,
        "last_day": day,
        "details": "عيد " * 40 + "\nEND:VEVENT",
    }
    ics = render_ics([entry], datetime(2026, 1, 1, tzinfo=UTC))
    assert "SUMMARY:Eid\\; fun\\, food\\\\\r\n" in ics
    assert ics.count("\r\nEND:VEVENT\r\n") == 1
    assert all(len(line.encode()) <= 75 for line in ics.split("\r\n"))


# ---------------------------------------------------------------- homework


async def test_homework_is_ticked_per_child(app, at):
    _, fam, (one, two), ((cls, teacher),) = await school(children=2)
    stranger = await f.create_user()
    at(2026, 10, 6)
    async with await f.login(app, teacher) as c:
        for sunday, homework in (("2026-09-27", "Old"), (SUNDAYS[0], "Practice Al-Fatiha")):
            body = {"covered": "Letters", "homework": homework}
            assert (await c.put(f"{V1}/newsletters/{cls}/{sunday}", json=body)).status_code == 204
    async with await f.login(app, fam) as c, await f.login(app, stranger) as x:
        got = (await c.get(f"{V1}/me/homework")).json()
        assert [(h["student_id"], h["homework"], h["done"]) for h in got] == [
            (one, "Practice Al-Fatiha", False),
            (two, "Practice Al-Fatiha", False),
        ]
        url = f"{V1}/me/homework/{got[0]['newsletter_id']}/{one}"
        assert (await x.put(url, json={"done": True})).status_code == 404
        for done in (True, True, False, True):
            assert (await c.put(url, json={"done": done})).status_code == 204
        assert [h["done"] for h in (await c.get(f"{V1}/me/homework")).json()] == [True, False]


# ---------------------------------------------------------------- payments


async def billed(app):
    principal, fam, _, _ = await school()
    async with await f.login(app, principal) as c:
        await c.put(f"{V1}/tuition/settings", json=FEES)
    async with await f.login(app, fam) as c:
        return principal, fam, (await c.get(f"{V1}/me/payments")).json()["charges"][0]


async def test_a_sent_payment_counts_only_once_confirmed_and_pauses_reminders(app, at):
    principal, fam, charge = await billed(app)
    stranger = await f.create_user()
    at(2026, 10, 9)
    url = f"{V1}/me/payments/{charge['id']}/notice"
    sent = {"amount_cents": 5000, "method": "zelle", "sent_on": "2026-10-08", "note": None}
    async with await f.login(app, fam) as c, await f.login(app, stranger) as x:
        assert (await x.put(url, json=sent)).status_code == 404
        assert (await c.put(url, json={**sent, "amount_cents": 5001})).status_code == 409
        assert (await c.put(url, json=sent)).status_code == 204
        before = len(await f.outbox("payment_reminder"))
        await run_scheduled()
        assert len(await f.outbox("payment_reminder")) == before
        (mine, *_) = (await c.get(f"{V1}/me/payments")).json()["charges"]
        assert mine["paid_cents"] == 0 and mine["notice"]["amount_cents"] == 5000
        async with await f.login(app, principal) as boss:
            assert (await boss.get(f"{V1}/me/alerts")).json()["payment_notices"] == 1
            assert (await boss.post(f"{V1}/tuition/notices/{mine['notice']['id']}/reject")).status_code == 204
            assert len(await f.outbox("payment_not_found")) == 1
            await run_scheduled()
            assert len(await f.outbox("payment_reminder")) == before + 1  # reminders are back
            await c.put(url, json=sent)
            (mine, *_) = (await c.get(f"{V1}/me/payments")).json()["charges"]
            assert (await boss.post(f"{V1}/tuition/notices/{mine['notice']['id']}/confirm")).status_code == 201
        (mine, *_) = (await c.get(f"{V1}/me/payments")).json()["charges"]
        assert mine["status"] == "paid" and mine["notice"] is None and mine["payments"][0]["paid_on"] == "2026-10-08"


async def test_an_unchecked_notice_stops_pausing_reminders_after_a_week(app, at):
    _, fam, charge = await billed(app)
    async with await f.login(app, fam) as c:
        sent = {"amount_cents": 5000, "method": "check", "sent_on": "2026-10-01"}
        await c.put(f"{V1}/me/payments/{charge['id']}/notice", json=sent)
    for day, reminders in ((7, 0), (9, 1)):
        at(2026, 10, day)
        await run_scheduled()
        assert len(await f.outbox("payment_reminder")) == reminders


async def test_receipts_are_only_for_the_family_that_paid(app, at):
    principal, fam, charge = await billed(app)
    async with await f.login(app, principal) as c:
        body = {"amount_cents": 5000, "method": "cash", "paid_on": "2026-10-01"}
        payment = (await c.post(f"{V1}/tuition/charges/{charge['id']}/payments", json=body)).json()["id"]
        assert (await c.get(f"{V1}/me/receipts.pdf", params={"payment_id": payment})).status_code == 404
    async with await f.login(app, fam) as c:
        for params in ({"payment_id": payment}, {"year": 2026}, {}):
            r = await c.get(f"{V1}/me/receipts.pdf", params=params)
            assert r.status_code == 200 and r.content.startswith(b"%PDF")
        assert (await c.get(f"{V1}/me/receipts.pdf", params={"year": 2025})).status_code == 404


async def test_receipts_have_what_an_expense_claim_needs(app, at):
    principal, fam, charge = await billed(app)
    async with await f.login(app, principal) as c:
        body = {"amount_cents": 3000, "method": "check", "paid_on": "2026-10-01"}
        payment = (await c.post(f"{V1}/tuition/charges/{charge['id']}/payments", json=body)).json()["id"]

    async def text(c, **params):
        content = (await c.get(f"{V1}/me/receipts.pdf", params=params)).content
        return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(content)).pages).split())

    async with await f.login(app, fam) as c:
        assert (await c.put(f"{V1}/me/receipt-address", json={"address": "1 Main St, Bellevue"})).status_code == 204
        assert (await c.get(f"{V1}/me/payments")).json()["receipt_address"] == "1 Main St, Bellevue"
        # Part paid: no receipt yet, for the payment or for the year.
        for params in ({"payment_id": payment}, {"year": 2026}):
            r = await c.get(f"{V1}/me/receipts.pdf", params=params)
            assert r.json()["error"]["code"] == "NOT_PAID_IN_FULL"
    async with await f.login(app, principal) as c:
        await c.post(f"{V1}/tuition/charges/{charge['id']}/payments", json={**body, "amount_cents": 2000})
    async with await f.login(app, fam) as c:
        one = await text(c, payment_id=payment)
        kids = [f"{s['first_name']} {s['last_name']}" for s in (await c.get(f"{V1}/me/students")).json()]
        for part in (f"R-2026-{payment:05d}", "22011 SE 20th St", "1 Main St", *kids, "Check"):
            assert part in one
        assert "Oct 1 to Oct 31, 2026" in one and "PAID IN FULL" in one and "donations" not in one
    async with await f.login(app, principal) as c:
        await c.put(f"{V1}/school-info", json={"class_times": "", "address": "New building", "contact": "555"})
    async with await f.login(app, fam) as c:
        await c.put(f"{V1}/me/receipt-address", json={"address": ""})
        one, year = await text(c, payment_id=payment), await text(c, year=2026)
        assert "PAID IN FULL" in one and "New building" in one and "1 Main St" not in one and "Jazakum" not in one
        assert "$50.00" in year and year.count("R-2026-") == 2


# ---------------------------------------------------------------- event sign-up sheets


def potluck(**changes):
    items = [{"kind": "bring", "name": "Snacks", "spots": 2}, {"kind": "help", "name": "Set up", "spots": 1}]
    return {"title": "Potluck", "details": "", "day": SUNDAYS[0], "items": items, **changes}


async def test_parents_fill_a_sheet_until_the_spots_run_out(app, at):
    manager = await f.create_user(Role.MANAGEMENT)
    one, _ = await f.create_child()
    two = await f.create_user()
    async with await f.login(app, manager) as staff, await f.login(app, one) as a, await f.login(app, two) as b:
        sheet = (await staff.post(f"{V1}/events", json=potluck(announce=True))).json()["id"]
        (mail,) = await f.outbox("announcement")  # families only: "two" has no child
        assert mail["to_email"] == one.email and "/#/events" in mail["params"]["body"]
        (seen,) = (await a.get(f"{V1}/events")).json()
        snacks, setup = (f"{V1}/events/items/{i['id']}/me" for i in seen["items"])
        assert (await a.put(snacks, json={"note": "Fruit"})).status_code == 204
        assert (await a.put(snacks, json={"note": "Fruit salad"})).status_code == 204  # changes the note
        assert (await a.put(setup, json={})).status_code == 204
        assert (await b.put(setup, json={})).json()["error"]["code"] == "SPOTS_FULL"
        (seen,) = (await b.get(f"{V1}/events")).json()
        (person,) = seen["items"][0]["people"]
        assert person == {"name": f"{one.first_name} T.", "email": None, "note": "Fruit salad", "mine": False}
        (seen,) = (await staff.get(f"{V1}/events")).json()
        assert seen["items"][0]["people"][0]["email"] == one.email

        # Lines people signed up for can't quietly disappear or shrink.
        keep_setup = [{"id": seen["items"][1]["id"], "kind": "help", "name": "Set up", "spots": 3}]
        url = f"{V1}/events/{sheet}"
        assert (await staff.put(url, json=potluck(items=keep_setup))).json()["error"]["code"] == "SPOTS_TAKEN"
        await a.delete(snacks)
        assert (await staff.put(url, json=potluck(items=keep_setup))).status_code == 204
        assert (await b.put(setup, json={})).status_code == 204
        assert (await b.put(snacks, json={})).status_code == 404

        at(2026, 10, 3)
        await run_scheduled()
        await run_scheduled()
        assert {m["to_email"] for m in await f.outbox("event_reminder")} == {one.email, two.email}
        assert len(await f.outbox("event_reminder")) == 2
        assert (await staff.delete(url)).status_code == 204
    assert len(await f.outbox("event_cancelled")) == 2


async def test_sheet_lines_belong_to_their_sheet(app, at):
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, principal) as c:
        ids = [(await c.post(f"{V1}/events", json=potluck())).json()["id"] for _ in range(2)]
        line = (await c.get(f"{V1}/events")).json()[0]["items"][0]
        stolen = potluck(items=[{"id": line["id"], "kind": "help", "name": "Mine", "spots": 1}])
        assert (await c.put(f"{V1}/events/{ids[1]}", json=stolen)).status_code == 404
        assert (await c.post(f"{V1}/events", json=potluck(items=[]))).status_code == 422
    assert await f.outbox("announcement") == []


# ---------------------------------------------------------------- teachers' hours


async def test_hours_and_pay_are_between_the_principal_and_that_teacher(app, at):
    principal = await f.create_user(Role.PRINCIPAL)
    teacher, other = await f.create_user(Role.TEACHER), await f.create_user(Role.TEACHER)
    at(2026, 11, 2)
    entry = {"day": "2026-10-04", "minutes": 150, "note": "Teaching"}
    async with await f.login(app, principal) as boss, await f.login(app, teacher) as t, await f.login(app, other) as o:
        assert (await t.post(f"{V1}/me/timesheet", json=entry)).status_code == 403  # not turned on
        for who in (teacher, other):
            r = await boss.put(f"{V1}/timesheets/{who.id}/access", json={"enabled": True})
            assert r.status_code == 204
        made = (await t.post(f"{V1}/me/timesheet", json=entry)).json()["id"]
        assert (await t.post(f"{V1}/me/timesheet", json={**entry, "day": "2026-11-03"})).status_code == 422
        assert (await t.post(f"{V1}/me/timesheet", json={**entry, "minutes": 1400})).status_code == 409  # over 24 hours
        assert (await o.put(f"{V1}/me/timesheet/{made}", json=entry)).status_code == 404
        assert (await o.get(f"{V1}/me/timesheet")).json() == {"enabled": True, "months": []}
        assert (await boss.get(f"{V1}/me/alerts")).json()["timesheets"] == 1

        url = f"{V1}/timesheets/{teacher.id}/2026-10-01"
        pay = {"minutes": 150, "amount_cents": 7500, "paid_on": None, "note": "Thank you"}
        await t.put(f"{V1}/me/timesheet/{made}", json={**entry, "minutes": 180})
        assert (await boss.put(url, json=pay)).json()["error"]["code"] == "HOURS_CHANGED"
        assert (await boss.put(url, json={**pay, "minutes": 180})).status_code == 204
        (mail,) = await f.outbox("pay_entered")
        assert mail["to_email"] == teacher.email and "75" not in str({**mail["params"], "first_name": ""})

        (month,) = (await t.get(f"{V1}/me/timesheet")).json()["months"]
        assert month["pay"] == {**pay, "minutes": 180}
        assert (await o.get(f"{V1}/me/timesheet")).json()["months"] == []
        assert (await boss.get(f"{V1}/me/alerts")).json()["timesheets"] == 0
        for r in (
            await t.post(f"{V1}/me/timesheet", json=entry),
            await t.put(f"{V1}/me/timesheet/{made}", json=entry),
            await t.delete(f"{V1}/me/timesheet/{made}"),
        ):
            assert r.json()["error"]["code"] == "MONTH_CLOSED"
        assert (await boss.delete(url)).status_code == 204  # opens the month again
        assert (await t.put(f"{V1}/me/timesheet/{made}", json={**entry, "day": "2026-10-11"})).status_code == 204

        await boss.put(f"{V1}/timesheets/{teacher.id}/access", json={"enabled": False})
        assert (await t.post(f"{V1}/me/timesheet", json=entry)).status_code == 403
        assert len((await t.get(f"{V1}/me/timesheet")).json()["months"]) == 1  # still there to read
        rows = (await boss.get(f"{V1}/timesheets", params={"month": "2026-10-20"})).json()
        assert {(r["teacher_id"], r["enabled"], r["minutes"]) for r in rows} == {
            (teacher.id, False, 150),
            (other.id, True, 0),
        }
        parent = await f.create_user()
        r = await boss.put(f"{V1}/timesheets/{parent.id}/access", json={"enabled": True})
        assert r.status_code == 404


# ---------------------------------------------------------------- reports


async def insights(app, user):
    async with await f.login(app, user) as c:
        return (await c.get(f"{V1}/admin/insights")).json()


async def test_follow_up_counts_absences_in_a_row_without_the_excused_ones(app, at):
    principal, _, (one, two), ((cls, teacher),) = await school(children=2)
    at(2026, 10, 26)
    for day, a in zip(SUNDAYS, ("absent", "absent", "other", "absent"), strict=True):
        await mark(app, teacher, cls, day, **{f"s{one}": a, f"s{two}": "on_time"})
    got = await insights(app, principal)
    assert [(c["student_id"], c["absences_in_row"], c["rate"]) for c in got["follow_up"]] == [(one, 3, 0)]
    assert got["latest_day"] == {"day": SUNDAYS[3], "came": 1, "expected": 2, "usual": 1}
    async with await f.login(app, principal) as c:
        body = {"absences_in_row": 4, "low_rate_percent": 1}
        await c.put(f"{V1}/admin/follow-up-settings", json=body)
        assert (await c.get(f"{V1}/admin/follow-up-settings")).json() == body
    assert len((await insights(app, principal))["follow_up"]) == 1  # 0% is still under 1%
    await mark(app, teacher, cls, SUNDAYS[3], **{f"s{one}": "tardy"})
    assert (await insights(app, principal))["follow_up"] == []


async def test_a_finished_follow_up_comes_back_only_after_a_new_absence(app, at):
    principal, _, (kid,), ((cls, teacher),) = await school()
    at(2026, 10, 19)
    for day in SUNDAYS[:3]:
        await mark(app, teacher, cls, day, **{f"s{kid}": "absent"})
    url = f"{V1}/admin/follow-ups/{kid}"
    async with await f.login(app, principal) as c:
        assert len((await insights(app, principal))["follow_up"]) == 1
        assert (await c.put(url, json={"note": "Back from a trip on Sunday"})).status_code == 204
        got = await insights(app, principal)
        assert got["follow_up"] == [] and got["followed_up"][0]["note"] == "Back from a trip on Sunday"
        await c.delete(url)
        got = await insights(app, principal)
        assert len(got["follow_up"]) == 1 and got["followed_up"] == []
        await c.put(url, json={})
        assert (await c.put(f"{V1}/admin/follow-ups/999999", json={})).status_code == 404
    at(2026, 10, 26)
    assert (await insights(app, principal))["follow_up"] == []
    await mark(app, teacher, cls, SUNDAYS[3], **{f"s{kid}": "absent"})
    assert len((await insights(app, principal))["follow_up"]) == 1


# ---------------------------------------------------------------- the checklist and the teachers' rating


async def checklist_of(app, teacher):
    async with await f.login(app, teacher) as c:
        got = (await c.get(f"{V1}/me/checklist")).json()
        return got, {i["key"]: i["done"] for x in got["classes"] for i in x["items"]}


async def test_the_checklist_ticks_itself_and_one_email_lists_the_rest(app, at):
    principal, _, (one, two), ((cls, teacher),) = await school(children=2)
    at(2026, 10, 3)
    async with await f.login(app, principal) as boss:
        item = (await boss.post(f"{V1}/admin/checklist-items", json={"name": "Clean the room"})).json()["id"]
        await boss.put(f"{V1}/timesheets/{teacher.id}/access", json={"enabled": True})
    at(2026, 10, 4, hour=22)  # Sunday, 3 pm
    await run_scheduled()
    assert await f.outbox("after_class") == []  # school didn't meet
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{one}": "on_time"})
    assert (await checklist_of(app, teacher))[1]["attendance"] is False  # one child isn't marked
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{two}": "absent"})
    at(2026, 10, 4, hour=20)
    await run_scheduled()
    assert await f.outbox("after_class") == []  # not before 2 pm
    at(2026, 10, 4, hour=22)
    for _ in range(2):
        await run_scheduled()
    (mail,) = await f.outbox("after_class")
    assert mail["to_email"] == teacher.email and mail["params"]["hours"] is True
    assert "Clean the room" in mail["params"]["left"] and len(mail["params"]["left"]) == 4
    async with await f.login(app, teacher) as c:
        body = {"student_ids": [one, two], "stars": 1, "reason": "grace"}
        assert len((await c.post(f"{V1}/progress/classes/{cls}/stars", json=body)).json()["ids"]) == 2
        await c.post(f"{V1}/progress/classes/{cls}/students/{one}/comments", json={"body": "Kind today"})
        await c.put(f"{V1}/newsletters/{cls}/{SUNDAYS[0]}", json={"covered": "Letters"})
        await c.post(f"{V1}/me/timesheet", json={"day": SUNDAYS[0], "minutes": 90})
        for _ in range(2):
            r = await c.put(f"{V1}/me/checklist/{item}", json={"day": SUNDAYS[0], "done": True})
            assert r.status_code == 204
        for day in ("2026-10-05", "2026-09-13", SUNDAYS[1]):
            r = await c.put(f"{V1}/me/checklist/{item}", json={"day": day, "done": True})
            assert r.json()["error"]["code"] == "INVALID_DAY"
    got, done = await checklist_of(app, teacher)
    assert all(done.values()) and [(i["key"], i["done"]) for i in got["general"]] == [("hours", True), ("own", True)]
    async with await f.login(app, principal) as boss:
        (t,) = (await boss.get(f"{V1}/admin/reports")).json()["teachers"]
        assert (t["starred"], t["updated"], t["students"], t["left"]) == (2, 1, 2, [])
        # Attendance, stars and the newsletter are done, half have a comment; hours and the room aren't due yet.
        assert (t["newsletters_done"], t["newsletters_due"], t["checklist_due"], t["score"]) == (1, 1, 0, 88)
        at(2026, 10, 6)
        (t,) = (await boss.get(f"{V1}/admin/reports")).json()["teachers"]
        assert (t["checklist_done"], t["checklist_due"], t["score"]) == (2, 2, 90)
        assert (await boss.delete(f"{V1}/admin/checklist-items/{item}")).status_code == 204
        assert (await boss.delete(f"{V1}/admin/checklist-items/{item}")).status_code == 404


async def test_who_uses_the_portal_and_how_often(app, at):
    principal, fam, _, ((_, teacher),) = await school()
    async with await f.login(app, teacher) as c:
        for day, hour in ((1, 16), (1, 20), (4, 20), (4, 20)):  # two visits, then one looked at twice
            at(2026, 10, day, hour=hour)
            assert (await c.post(f"{V1}/me/visit")).status_code == 204
    at(2026, 11, 2)
    async with await f.login(app, principal) as c:
        got = (await c.get(f"{V1}/admin/portal-use")).json()
    people = {p["id"]: p for p in got["people"]}
    assert got["since"] == "2026-10-01"
    assert (people[teacher.id]["days"], people[teacher.id]["visits"]) == (1, 1)  # October 1 is over 30 days ago
    assert people[teacher.id]["last_at"].startswith("2026-10-04")
    assert (people[fam.id]["last_at"], people[fam.id]["days"]) == (None, 0)
    assert [(w["sunday"], w["people"]) for w in got["weeks"]] == [("2026-09-27", 1), ("2026-10-04", 1)]


async def test_parents_who_stay_away_get_a_kind_email_three_times_at_most(app, at):
    principal, fam, (kid,), ((cls, teacher),) = await school()
    never, other_kid = await f.create_child()
    await f.sign_up(never, other_kid, cls)
    await f.create_child()  # not in a class: no email
    async with get_db().sessionmaker() as session, session.begin():
        await session.execute(update(users_t).values(created_at=datetime(2026, 9, 1, tzinfo=UTC)))
    here = await f.login(app, fam)
    async with here:
        assert (await here.post(f"{V1}/me/visit")).status_code == 204  # Thursday, October 1

    async def emails(*ymd, hour=25):
        at(*ymd[:2], ymd[2] + hour // 24, hour=hour % 24)  # 25:00 UTC is 6 pm at the school
        await run_scheduled()
        return sorted(m["to_email"] for m in await f.outbox("miss_you"))

    for day in ("2026-10-11", "2026-10-25", "2026-11-08", "2026-11-22"):
        at(2026, 11, 23)
        await mark(app, teacher, cls, day, **{f"s{kid}": "on_time"})
    assert await emails(2026, 10, 15) == []  # off until the Principal turns it on
    async with await f.login(app, principal) as c:
        assert (await c.put(f"{V1}/admin/portal-use", json={"miss_you_days": 3})).status_code == 422
        assert (await c.put(f"{V1}/admin/portal-use", json={"miss_you_days": 14})).status_code == 204
    async with await f.login(app, teacher) as c:
        await c.post(f"{V1}/progress/classes/{cls}/stars", json={"student_ids": [kid], "stars": 2, "reason": "grace"})
    both = sorted([fam.email, never.email])
    assert await emails(2026, 10, 14) == []  # a Wednesday
    assert await emails(2026, 10, 15, hour=22) == []  # not yet evening
    assert await emails(2026, 10, 15) == both
    (mail,) = [m for m in await f.outbox("miss_you") if m["to_email"] == fam.email]
    assert mail["params"]["visited"] and mail["params"]["stars"][0]["stars"] == 2
    assert len(await emails(2026, 10, 22)) == 2
    async with await f.login(app, fam) as c:
        await c.post(f"{V1}/me/visit")  # back again on October 22
    assert len(await emails(2026, 10, 29)) == 3  # only the one still away
    assert len(await emails(2026, 11, 12)) == 5
    assert len(await emails(2026, 11, 26)) == 6  # the other one has had three in a row
    assert len(await emails(2026, 12, 17)) == 6  # a school break
    async with await f.login(app, principal) as c:
        got = (await c.get(f"{V1}/admin/portal-use")).json()
    assert got["miss_you_days"] == 14
    assert {p["id"]: p["reminded"] for p in got["people"]}[never.id] == "2026-11-12"


async def test_attendance_counts_when_taken_on_the_day_and_teachers_see_only_their_own_rating(app, at):
    _, fam, (one, two), ((cls, teacher), (late_cls, late)) = await school(children=2, classes=2)

    async def mine(user):
        async with await f.login(app, user) as c:
            return (await c.get(f"{V1}/me/rating")).json()

    at(2026, 10, 3)
    async with await f.login(app, fam) as c:
        body = {"student_id": two, "day": SUNDAYS[0], "note": "Travel"}
        assert (await c.post(f"{V1}/me/absences", json=body)).status_code == 204
    at(2026, 10, 4)
    await run_scheduled()  # the reported absence is marked by the app
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{one}": "absent"})
    got = await mine(late)
    assert (got["attendance_done"], got["attendance_due"]) == (0, 0)  # the day isn't over
    at(2026, 10, 5)
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{one}": "tardy"})  # a correction keeps it in time
    await mark(app, late, late_cls, SUNDAYS[0], **{f"s{one}": "on_time"})
    for user, done in ((teacher, 1), (late, 0)):
        got = await mine(user)
        assert (got["id"], got["attendance_done"], got["attendance_due"]) == (user.id, done, 1)
    assert await mine(await f.create_user(Role.TEACHER)) is None


async def test_late_newsletters_and_late_answers_lower_the_rating(app, at):
    principal, fam, (kid,), ((cls, teacher),) = await school()

    async def rating():
        async with await f.login(app, principal) as c:
            (t,) = (await c.get(f"{V1}/admin/reports")).json()["teachers"]
            return t["newsletters_done"], t["newsletters_due"], t["answers_done"], t["answers_due"], t["score"]

    at(2026, 10, 4)
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{kid}": "on_time"})
    async with await f.login(app, fam) as p:
        body = {"kind": "teacher", "teacher_id": teacher.id, "subject": "Hello", "body": "How is he doing?"}
        threads = [(await p.post(f"{V1}/messages", json=body)).json()["id"] for _ in range(2)]
    at(2026, 10, 6, hour=15)  # 8 am on Tuesday: neither is due yet
    assert await rating() == (0, 0, 0, 0, 33)
    async with await f.login(app, teacher) as c:
        assert (await c.post(f"{V1}/messages/{threads[0]}/replies", json={"body": "Well!"})).status_code == 204
    at(2026, 10, 6, hour=21)
    async with await f.login(app, teacher) as c:
        await c.put(f"{V1}/newsletters/{cls}/{SUNDAYS[0]}", json={"covered": "Letters"})  # after families got theirs
    assert await rating() == (0, 1, 1, 2, 30)


async def test_a_teacher_without_school_days_has_no_rating(app, at):
    principal, _, _, _ = await school()
    async with await f.login(app, principal) as c:
        (t,) = (await c.get(f"{V1}/admin/reports")).json()["teachers"]
    assert (t["score"], t["attendance_due"], t["left"]) == (None, 0, [])


async def test_missing_safety_and_tuition_on_home(app, at):
    principal, fam, charge = await billed(app)
    manager = await f.create_user(Role.MANAGEMENT)
    got = await insights(app, principal)
    assert len(got["missing_safety"]) == 1 and got["missing_safety"][0]["email"] == fam.email
    at(2026, 11, 10)
    got = (await insights(app, principal))["quarter_tuition"]
    assert (got["owed_cents"], got["late_cents"], len(got["late_families"])) == (5000, 5000, 1)
    assert charge["due_date"] < "2026-10-11"
    got = await insights(app, manager)
    assert got["tuition"] is None and got["quarter_tuition"] is None


async def test_reports_page(app, at):
    principal, _, (kid,), ((cls, teacher),) = await school()
    at(2026, 10, 8)
    await mark(app, teacher, cls, SUNDAYS[0], **{f"s{kid}": "tardy"})
    async with await f.login(app, principal) as c:
        got = (await c.get(f"{V1}/admin/reports")).json()
    assert [(s["id"], s["students"], s["waitlist"]) for s in got["seats"]] == [(cls, 1, 0)]
    assert [(x["tardy"], x["marks"]) for x in got["late"]] == [(1, 1)]
    (t,) = got["teachers"]
    assert (t["attendance_done"], t["attendance_due"], t["newsletters_done"], t["newsletters_due"]) == (
        0,
        1,
        0,
        1,
    )  # taken on Thursday
    async with await f.login(app, await f.create_user(Role.MANAGEMENT)) as c:
        assert (await c.get(f"{V1}/admin/reports")).json()["teachers"] is None


async def test_enrollment_changes_ignore_the_first_list_and_the_yearly_reset(app, at):
    principal, _, _, ((cls, _),) = await school()
    async with engine_tx() as tx:
        await record_changes(tx)  # one child was already here
    at(2026, 11, 2)
    fam, kid = await f.create_child()
    enrollment = await f.sign_up(fam, kid, cls)
    async with engine_tx() as tx:
        await enrollments.approve(tx, f.actor(principal), enrollment)
        await record_changes(tx)
        await record_changes(tx)
    at(2026, 12, 1)
    async with engine_tx() as tx:
        await people.delete_student(tx, f.actor(principal), kid, as_staff=True)
        await record_changes(tx)

    async def months():
        async with await f.login(app, principal) as c:
            rows = (await c.get(f"{V1}/admin/reports")).json()["enrollment"]
            return [(m["month"][:7], m["joined"], m["left"], m["total"]) for m in rows]

    expected = [("2026-10", 0, 0, 1), ("2026-11", 1, 0, 2), ("2026-12", 0, 1, 1)]
    assert await months() == expected
    async with await f.login(app, principal) as c:
        await c.post(f"{V1}/admin/year-reset", json={"confirm": True})
    assert await months() == [*expected[:2], ("2026-12", 0, 1, 0)]
    async with get_db().sessionmaker() as session:
        rows = (await session.execute(select(enrollment_changes_t.c.counted))).scalars().all()
    assert rows.count(False) == 2


# ---------------------------------------------------------------- the week at home


async def test_the_week_at_home_changes_on_tuesday_with_the_newsletter(app, at):
    principal, fam, (kid,), ((cls, teacher),) = await school()
    stranger, other_kid = await f.create_child()
    at(2027, 1, 3)
    async with await f.login(app, teacher) as c:
        await c.put(f"{V1}/newsletters/{cls}/2027-01-03", json={"covered": "Surah Al-Fil"})
        await c.post(f"{V1}/progress/classes/{cls}/stars", json={"student_ids": [kid], "stars": 2, "reason": "grace"})
        weeks = (await c.get(f"{V1}/value-weeks")).json()
    assert [w["value"][0] for w in weeks] == list("grrep")  # they take turns in the order of GROWTH
    async with await f.login(app, principal) as c:
        note = {"value": "patience", "note": "We practise waiting our turn."}
        assert (await c.put(f"{V1}/value-weeks/2027-01-03", json=note)).status_code == 204
        assert (await c.put(f"{V1}/value-weeks/2027-01-04", json=note)).status_code == 422
        assert (await c.put(f"{V1}/value-weeks/2027-01-10", json={"value": "behavior"})).status_code == 422
    async with await f.login(app, fam) as c:

        async def week():
            return (await c.get(f"{V1}/me/week")).json()

        assert (await week())["sunday"] == "2026-12-27"  # Sunday's news isn't out yet
        at(2027, 1, 5)
        got = await week()
        assert got["sunday"] == "2027-01-03" and got["value"]["value"] == "patience" and got["value"]["chosen"]
        (child,) = got["children"]
        assert child["classes"][0]["covered"] == "Surah Al-Fil" and child["stars"] == [{"value": "grace", "stars": 2}]

        star = f"{V1}/me/home-stars/{kid}"
        for given in (True, True, False, True):
            assert (await c.put(f"{star}/patience", json={"given": given})).status_code == 204
        assert (await c.put(f"{star}/behavior", json={"given": True})).status_code == 422
        assert (await c.put(f"{V1}/me/home-stars/{other_kid}/grace", json={"given": True})).status_code == 404
        got = await week()
        assert got["children"][0]["home"] == [{"day": "2027-01-05", "value": "patience"}]
        assert got["streak"] == {"weeks": 1, "this_week": True}
        report = (await c.get(f"{V1}/students/{kid}/report")).json()
        assert report["points"]["stars"] == 2  # home stars are never points
        assert [v["home"] for v in report["growth"]["values"]] == [0, 0, 0, 0, 1, 0]
        assert (await c.get(f"{V1}/students/{kid}/report.pdf")).content.startswith(b"%PDF")

        for _ in range(2):
            assert (await c.put(f"{V1}/me/thanks/{teacher.id}")).status_code == 204
        assert (await week())["teachers"][0]["thanked"]
        assert (await c.put(f"{V1}/me/thanks/{principal.id}")).status_code == 404
    async with await f.login(app, stranger) as c:
        assert (await c.put(f"{V1}/me/thanks/{teacher.id}")).status_code == 404
        assert (await c.get(f"{V1}/me/week")).json()["children"] == []
    async with await f.login(app, teacher) as c:
        assert len((await c.get(f"{V1}/me/thanks")).json()) == 1
    await run_scheduled()
    (mail,) = await f.outbox("weekly_newsletter")
    assert mail["params"]["value"] == "Take Time to Grow"


async def test_staff_see_who_ticked_the_homework_and_get_every_newsletter(app, at):
    principal, fam, (one, _), ((cls, teacher), (_, other)) = await school(children=2, classes=2)
    await f.create_user(Role.TEACHER)  # without a class: no email
    at(2026, 10, 5)
    body = {"covered": "Letters", "homework": "Read"}

    async def ticks(user):
        async with await f.login(app, user) as c:
            rows = (await c.get(f"{V1}/newsletters", params={"sunday": SUNDAYS[0]})).json()
            return {r["id"]: r["ticks"] for r in rows}

    async with await f.login(app, teacher) as c:
        await c.put(f"{V1}/newsletters/{cls}/{SUNDAYS[0]}", json=body)
    assert (await ticks(teacher))[cls] is None  # parents don't see it yet
    async with await f.login(app, other) as c:
        assert (await c.get(f"{V1}/me/newsletter-copy")).json() == {"on": True}
        assert (await c.put(f"{V1}/me/newsletter-copy", json={"on": False})).status_code == 204
        assert (await c.get(f"{V1}/me/newsletter-copy")).json() == {"on": False}
    at(2026, 10, 6)
    for _ in range(2):
        await run_scheduled()
    mails = await f.outbox("staff_newsletter")
    assert sorted(m["to_email"] for m in mails) == sorted([principal.email, teacher.email])
    assert mails[0]["params"]["classes"][0]["children"] == []
    async with await f.login(app, fam) as c:
        h = next(h for h in (await c.get(f"{V1}/me/homework")).json() if h["student_id"] == one)
        await c.put(f"{V1}/me/homework/{h['newsletter_id']}/{one}", json={"done": True})
    for user in (teacher, principal):
        got = (await ticks(user))[cls]
        assert (len(got["done"]), len(got["not_yet"])) == (1, 1)
    assert cls not in await ticks(other)
    async with await f.login(app, principal) as c:
        (row,) = (await c.get(f"{V1}/admin/analytics")).json()["homework"]
    assert (row["id"], row["weeks"], row["done"], row["total"], len(row["none"])) == (cls, 1, 1, 2, 1)


async def test_a_student_who_changes_class_keeps_everything(app, at):
    principal, fam, (kid,), ((old, before), *_) = await school()
    new_teacher = await f.create_user(Role.TEACHER)
    new = await f.create_class(teacher=new_teacher, period=Period.ONE)
    at(2026, 10, 4)
    await mark(app, before, old, SUNDAYS[0], **{f"s{kid}": "tardy"})
    async with await f.login(app, before) as c:
        await c.post(f"{V1}/progress/classes/{old}/stars", json={"student_ids": [kid], "stars": 2, "reason": "grace"})
        await c.post(f"{V1}/progress/classes/{old}/students/{kid}/comments", json={"body": "Reads well"})
    at(2026, 10, 7)
    async with await f.login(app, principal) as c:
        rows = (await c.get(f"{V1}/admin/classes")).json()
        enrollment = next(r["enrollment_id"] for x in rows if x["id"] == old for r in x["roster"])
        move = f"{V1}/admin/enrollments/{enrollment}/move"
        assert (await c.post(move, json={"class_id": old})).status_code == 409
        assert (await c.post(move, json={"class_id": new})).status_code == 204
        rows = {x["id"]: x["roster"] for x in (await c.get(f"{V1}/admin/classes")).json()}
        assert rows[old] == [] and [r["status"] for r in rows[new]] == ["approved"]
    assert await f.outbox("enrollment_removed") == [] and len(await f.outbox("class_changed")) == 1
    async with await f.login(app, new_teacher) as c:
        sheet = (await c.get(f"{V1}/attendance/classes/{new}")).json()
        assert sheet["records"] == []
        assert [(m["student_id"], m["day"], m["status"]) for m in sheet["earlier"]] == [(kid, SUNDAYS[0], "tardy")]
        report = (await c.get(f"{V1}/students/{kid}/report")).json()
        assert report["attendance"]["tardy"] == 1 and report["growth"]["year"] == 2
        assert [x["body"] for x in report["comments"]] == ["Reads well"]
    await mark(app, new_teacher, new, SUNDAYS[0], **{f"s{kid}": "on_time"})  # a mark here wins
    async with await f.login(app, new_teacher) as c:
        assert (await c.get(f"{V1}/attendance/classes/{new}")).json()["earlier"] == []
    async with await f.login(app, fam) as c:
        assert len((await c.get(f"{V1}/me/attendance")).json()[0]["records"]) == 2


async def test_a_streak_survives_breaks_but_not_a_missed_school_week(app, at):
    _, fam, (kid,), ((cls, teacher),) = await school()

    async def star():
        async with await f.login(app, fam) as c:
            await c.put(f"{V1}/me/home-stars/{kid}/grace", json={"given": True})

    async def weeks():
        async with await f.login(app, fam) as c:
            return (await c.get(f"{V1}/me/week")).json()["streak"]["weeks"]

    for month, day in ((10, 4), (10, 11), (10, 25)):  # no school on October 18
        at(2026, month, day)
        await mark(app, teacher, cls, f"2026-{month}-{day:02}", **{f"s{kid}": "on_time"})
        await star()
    assert await weeks() == 3
    at(2026, 11, 1)
    await mark(app, teacher, cls, "2026-11-01", **{f"s{kid}": "on_time"})
    assert await weeks() == 3  # this week still has time
    at(2026, 11, 8)
    assert await weeks() == 0


async def test_attendance_also_follows_a_student_removed_and_added_by_hand(app, at):
    principal, _, (kid,), ((old, before), *_) = await school()
    new = await f.create_class(period=Period.TWO)  # another period counts too, once the old one is empty
    at(2026, 10, 4)
    await mark(app, before, old, SUNDAYS[0], **{f"s{kid}": "absent"})
    async with await f.login(app, principal) as c:
        rows = (await c.get(f"{V1}/admin/classes")).json()
        enrollment = next(r["enrollment_id"] for x in rows if x["id"] == old for r in x["roster"])
        assert (await c.delete(f"{V1}/admin/enrollments/{enrollment}")).status_code == 204
        assert (await c.post(f"{V1}/admin/classes/{new}/enrollments", json={"student_id": kid})).status_code == 201
        sheet = (await c.get(f"{V1}/attendance/classes/{new}")).json()
        assert [(m["day"], m["status"]) for m in sheet["earlier"]] == [(SUNDAYS[0], "absent")]
        assert (await c.post(f"{V1}/admin/classes/{old}/enrollments", json={"student_id": kid})).status_code == 201
        assert (await c.get(f"{V1}/attendance/classes/{new}")).json()["earlier"] == []  # back in the old class
