"""Removal requests, linking, safety information, announcements, alerts, digests and staff logins."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.db.session import get_db
from app.models import enrollments_t, students_t
from app.models.enums import Period, Role
from app.services.engine import people
from app.services.engine.tx import SYSTEM, engine_tx
from app.services.notify.scheduled import run_scheduled
from tests import factories as f

V1 = "/api/v1"


async def taught_child():
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(teacher=teacher)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    return teacher, cls, fam, kid


async def mark(app, user, cls, kid, day, status):
    async with await f.login(app, user) as c:
        body = {"marks": [{"student_id": kid, "status": status}]}
        r = await c.put(f"{V1}/attendance/classes/{cls}/days/{day}", json=body)
        assert r.status_code == 204, r.text


async def child_ids():
    async with get_db().sessionmaker() as session:
        return set((await session.execute(select(students_t.c.id))).scalars())


# ---------------------------------------------------------------- removal


async def test_a_child_with_records_is_removed_only_by_the_principal(app):
    teacher, cls, fam, kid = await taught_child()
    await mark(app, teacher, cls, kid, "2026-09-20", "tardy")
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, fam) as p, await f.login(app, principal) as boss:
        assert (await p.delete(f"{V1}/me/students/{kid}")).json() == {"removed": False}
        assert (await p.get(f"{V1}/me/students")).json()[0]["removal_requested_at"]
        assert [r["student_id"] for r in (await boss.get(f"{V1}/admin/removals")).json()] == [kid]
        assert (await boss.get(f"{V1}/me/alerts")).json()["removals"] == 1

        await boss.post(f"{V1}/admin/removals/{kid}", json={"approve": False})
        assert kid in await child_ids() and (await boss.get(f"{V1}/admin/removals")).json() == []
        await p.delete(f"{V1}/me/students/{kid}")
        await p.delete(f"{V1}/me/students/{kid}/removal-request")
        assert (await boss.post(f"{V1}/admin/removals/{kid}", json={"approve": True})).status_code == 404

        await p.delete(f"{V1}/me/students/{kid}")
        assert (await boss.post(f"{V1}/admin/removals/{kid}", json={"approve": True})).status_code == 204
    assert kid not in await child_ids()
    assert [m["params"]["approved"] for m in await f.outbox("removal_decided")] == [False, True]


async def test_a_child_without_records_is_removed_at_once(app):
    _, _, fam, kid = await taught_child()
    async with await f.login(app, fam) as c:
        assert (await c.delete(f"{V1}/me/students/{kid}")).json() == {"removed": True}
        other = (await f.create_child())[1]
        assert (await c.delete(f"{V1}/me/students/{other}")).status_code == 404


# ---------------------------------------------------------------- linking


async def walk_in(first, last):
    async with engine_tx() as tx:
        return await people.create_student(tx, SYSTEM, family_id=None, first_name=first, last_name=last)


async def test_linking_joins_the_parents_copy_with_the_schools(app):
    fam, dup = await f.create_child()
    async with get_db().sessionmaker() as session:
        row = (await session.execute(select(students_t).where(students_t.c.id == dup))).one()
    first, second = await f.create_class(), await f.create_class(period=Period.TWO)
    kid = await walk_in(row.first_name.upper(), row.last_name)
    admin = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, admin) as c:
        await c.post(f"{V1}/admin/classes/{first}/enrollments", json={"student_id": kid})
        await f.sign_up(fam, dup, first)
        await f.sign_up(fam, dup, second)
        (found,) = (await c.get(f"{V1}/admin/unlinked-students")).json()
        assert [s["id"] for s in found["suggestions"]] == [fam.id]
        r = await c.post(f"{V1}/admin/students/{kid}/link", json={"family_id": fam.id})
        assert r.status_code == 204, r.text
        assert (await c.get(f"{V1}/admin/unlinked-students")).json() == []
    assert await child_ids() == {kid}
    async with get_db().sessionmaker() as session:
        rows = await session.execute(select(enrollments_t.c.student_id, enrollments_t.c.class_id))
        assert set(map(tuple, rows)) == {(kid, first), (kid, second)}


async def test_linking_refuses_when_both_have_records(app):
    teacher, cls, fam, kid = await taught_child()
    await mark(app, teacher, cls, kid, "2026-09-20", "tardy")
    async with get_db().sessionmaker() as session:
        row = (await session.execute(select(students_t).where(students_t.c.id == kid))).one()
    other = await walk_in(row.first_name, row.last_name)
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        r = await c.post(f"{V1}/admin/students/{other}/link", json={"family_id": fam.id})
        assert r.json()["error"]["code"] == "BOTH_HAVE_RECORDS"
        r = await c.post(f"{V1}/admin/students/{kid}/link", json={"family_id": fam.id})
        assert r.json()["error"]["code"] == "ALREADY_LINKED"


# ---------------------------------------------------------------- safety information

SAFETY = {
    "allergies": "Peanuts",
    "contact1_name": "Grandmother",
    "contact1_phone": "206-555-0100",
    "contact2_name": "",
    "contact2_phone": "",
    "pickup": "Parents or grandmother",
}


async def test_safety_is_written_by_parents_and_read_by_the_childs_teachers(app):
    teacher, cls, fam, kid = await taught_child()
    url = f"{V1}/safety/students/{kid}"
    async with await f.login(app, fam) as c:
        assert (await c.get(url)).json() is None
        assert (await c.put(url, json={**SAFETY, "contact1_phone": ""})).status_code == 422
        assert (await c.put(url, json=SAFETY)).status_code == 204
        assert (await c.get(url)).json()["allergies"] == "Peanuts"
    async with await f.login(app, teacher) as c:
        (row,) = (await c.get(f"{V1}/safety/classes/{cls}")).json()
        assert row["safety"]["allergies"] == "Peanuts" and row["parent"]["name"].startswith(fam.first_name)
        assert (await c.put(url, json=SAFETY)).status_code == 404
    for role in (Role.TEACHER, Role.FAMILY, Role.TREASURER):
        async with await f.login(app, await f.create_user(role)) as c:
            assert (await c.get(f"{V1}/safety/classes/{cls}")).status_code in (403, 404)
            assert (await c.get(url)).status_code == 404
            assert (await c.put(url, json=SAFETY)).status_code == 404
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        assert (await c.put(url, json={**SAFETY, "allergies": "None"})).status_code == 204
        assert "Peanuts" not in (await c.get(f"{V1}/admin/audit")).text


# ---------------------------------------------------------------- alerts and digests


@pytest.fixture
def at(frozen_clock):
    def move(day, hour, minute=0):  # October 2026; the school is 7 hours behind UTC
        frozen_clock.now = datetime(2026, 10, day, tzinfo=UTC) + timedelta(hours=hour + 7, minutes=minute)

    move(4, 10)  # Sunday morning
    return move


async def absences():
    await run_scheduled()
    return [m["params"] for m in await f.outbox("absence_alert")]


async def test_parents_hear_about_an_absence_once_that_day(app, at):
    teacher, cls, fam, kid = await taught_child()
    await mark(app, teacher, cls, kid, "2026-10-04", "absent")
    at(4, 10, 10)
    assert await absences() == []  # too soon: it may be a slip
    at(4, 10, 20)
    (alert,) = await absences()
    assert len(alert["children"]) == 1 and alert["day"] == "Sunday, October 4"
    await mark(app, teacher, cls, kid, "2026-10-04", "tardy")
    await mark(app, teacher, cls, kid, "2026-10-04", "absent")
    at(4, 12)
    assert len(await absences()) == 1
    assert (await f.outbox("absence_alert"))[0]["to_email"] == fam.email


async def test_corrected_and_old_absences_send_nothing(app, at):
    teacher, cls, _, kid = await taught_child()
    await mark(app, teacher, cls, kid, "2026-10-04", "absent")
    await mark(app, teacher, cls, kid, "2026-10-04", "on_time")
    await mark(app, teacher, cls, kid, "2026-09-27", "absent")
    at(4, 12)
    assert await absences() == []


async def test_each_family_gets_one_newsletter_email_on_wednesday(app, at):
    _, cls, fam, kid = await taught_child()
    second = await f.create_class(period=Period.TWO)
    await f.sign_up(fam, kid, second)
    await taught_child()  # a family whose class wrote nothing
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        for class_id, text in ((cls, "Letters"), (second, "Badr")):
            r = await c.put(f"{V1}/newsletters/{class_id}/2026-10-04", json={"covered": text})
            assert r.status_code == 204
    sent = []
    for day, hour in ((6, 12), (7, 8), (7, 9), (7, 15), (8, 9), (9, 9)):
        at(day, hour)
        await run_scheduled()
        sent.append(len(await f.outbox("weekly_newsletter")))
    assert sent == [0, 0, 1, 1, 1, 1]
    (mail,) = await f.outbox("weekly_newsletter")
    assert [(c["period"], len(c["children"])) for c in mail["params"]["classes"]] == [("Period 1", 1), ("Period 2", 1)]
    assert mail["to_email"] == fam.email and [c["covered"] for c in mail["params"]["classes"]] == ["Letters", "Badr"]


async def test_siblings_periods_are_combined_and_other_periods_left_out(app, at):
    fam, (one, two) = await f.create_family(2)
    p1, p2, p3 = [await f.create_class(period=p) for p in (Period.ONE, Period.TWO, Period.THREE)]
    for kid, class_id in ((one, p1), (two, p1), (two, p2)):
        await f.sign_up(fam, kid, class_id)
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        for class_id in (p1, p2, p3):
            await c.put(f"{V1}/newsletters/{class_id}/2026-10-04", json={"covered": f"Class {class_id}"})
    at(7, 9)
    await run_scheduled()
    (mail,) = await f.outbox("weekly_newsletter")
    got = [(c["period"], c["covered"], len(c["children"])) for c in mail["params"]["classes"]]
    assert got == [("Period 1", f"Class {p1}", 2), ("Period 2", f"Class {p2}", 1)]


# ---------------------------------------------------------------- announcements


async def test_announcements_reach_only_their_audience(app):
    teacher, _, fam, _ = await taught_child()
    childless = await f.create_user()
    await f.create_user(is_active=False)
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, principal) as c:
        assert (await c.get(f"{V1}/announcements/audiences")).json()["everyone"] == 3
        for audience in ("families", "staff"):
            body = {"title": f"For {audience}", "body": "No school this Sunday.", "audience": audience}
            assert (await c.post(f"{V1}/announcements", json=body)).status_code == 201
        assert len((await c.get(f"{V1}/announcements")).json()) == 2
    assert {m["to_email"] for m in await f.outbox("announcement")} == {fam.email, teacher.email, principal.email}
    for user, expected in ((fam, ["For families"]), (teacher, ["For staff"]), (childless, [])):
        async with await f.login(app, user) as c:
            assert [a["title"] for a in (await c.get(f"{V1}/announcements")).json()] == expected


async def approve_all(app, principal):
    async with await f.login(app, principal) as c:
        for e in (await c.get(f"{V1}/admin/enrollments?status=pending")).json():
            assert (await c.post(f"{V1}/admin/enrollments/{e['id']}/approve")).status_code < 300


async def titles(app, user):
    async with await f.login(app, user) as c:
        return [a["title"] for a in (await c.get(f"{V1}/announcements")).json()]


async def test_a_teacher_writes_only_to_the_families_of_their_own_class(app):
    teacher, cls, fam, _ = await taught_child()
    other_teacher, other_cls, other_fam, _ = await taught_child()
    principal = await f.create_user(Role.PRINCIPAL)
    await approve_all(app, principal)
    late_fam, late_kid = await f.create_child()
    await f.sign_up(late_fam, late_kid, cls)  # not approved yet
    text = {"title": "Bring your Qur'an", "body": "This Sunday."}
    async with await f.login(app, teacher) as c:
        choices = (await c.get(f"{V1}/announcements/audiences")).json()
        assert choices["everyone"] is None
        assert [(x["id"], x["families"]) for x in choices["classes"]] == [(cls, 1)]
        assert (await c.post(f"{V1}/announcements", json={**text, "class_id": cls})).status_code == 201
        assert (await c.post(f"{V1}/announcements", json={**text, "class_id": other_cls})).status_code == 404
        assert (await c.post(f"{V1}/announcements", json={**text, "audience": "families"})).status_code == 403
        both = {**text, "class_id": cls, "audience": "everyone"}
        assert (await c.post(f"{V1}/announcements", json=both)).status_code == 422
        assert (await c.post(f"{V1}/announcements", json=text)).status_code == 422
    assert [m["to_email"] for m in await f.outbox("announcement")] == [fam.email]
    for user in (fam, teacher, principal):
        assert await titles(app, user) == [text["title"]]
    for user in (other_fam, other_teacher, late_fam):
        assert await titles(app, user) == []

    # A new school year: next year's families don't see last year's class announcements.
    async with await f.login(app, principal) as c:
        assert (await c.post(f"{V1}/admin/year-reset", json={"confirm": True})).status_code < 300
    await f.sign_up(late_fam, late_kid, cls)
    await approve_all(app, principal)
    assert await titles(app, late_fam) == [] and await titles(app, principal) == [text["title"]]


async def test_announcements_are_corrected_or_removed_by_their_author_or_staff(app):
    teacher, cls, _, _ = await taught_child()
    other = await f.create_user(Role.TEACHER)
    principal = await f.create_user(Role.PRINCIPAL)
    await approve_all(app, principal)
    async with await f.login(app, teacher) as c:
        made = await c.post(f"{V1}/announcements", json={"title": "Quiz", "body": "Monday", "class_id": cls})
        url = f"{V1}/announcements/{made.json()['id']}"
        async with await f.login(app, other) as x:
            assert (await x.put(url, json={"title": "Hi", "body": "Hi"})).status_code == 404
            assert (await x.delete(url)).status_code == 404
        assert (await c.put(url, json={"title": "Quiz", "body": "Sunday"})).status_code == 204
        (shown,) = (await c.get(f"{V1}/announcements")).json()
        assert shown["body"] == "Sunday" and shown["updated_at"] and shown["can_edit"]
    assert len(await f.outbox("announcement")) == 1  # a correction isn't emailed
    async with await f.login(app, principal) as c:
        assert (await c.delete(url)).status_code == 204
    assert await titles(app, teacher) == []


# ---------------------------------------------------------------- front page and charts


async def test_visitors_see_the_front_page_details_the_principal_saved(app):
    principal = await f.create_user(Role.PRINCIPAL)
    empty = {"class_times": "", "address": "", "contact": ""}
    async with f.make_client(app) as visitor, await f.login(app, principal) as boss:
        assert (await visitor.get(f"{V1}/school-info")).json() == empty
        for times in ("Sundays 10 to 1", "Sundays 11 to 2"):
            assert (await boss.put(f"{V1}/school-info", json={**empty, "class_times": times})).status_code == 204
            assert (await visitor.get(f"{V1}/school-info")).json() == {**empty, "class_times": times}


async def test_chart_numbers(app):
    teacher, cls, _, kid = await taught_child()
    fam2, kid2 = await f.create_child()
    await f.sign_up(fam2, kid2, cls)
    for day, first, second in (("2026-09-20", "on_time", "absent"), ("2026-09-13", "tardy", "other")):
        await mark(app, teacher, cls, kid, day, first)
        await mark(app, teacher, cls, kid2, day, second)
    for role, sees_tuition in ((Role.PRINCIPAL, True), (Role.MANAGEMENT, False)):
        async with await f.login(app, await f.create_user(role)) as c:
            got = (await c.get(f"{V1}/admin/insights")).json()
        assert got["attendance"] == [
            {"day": "2026-09-13", "on_time": 0, "tardy": 1, "absent": 0},
            {"day": "2026-09-20", "on_time": 1, "tardy": 0, "absent": 1},
        ]
        assert [(c["id"], c["students"]) for c in got["classes"]] == [(cls, 2)]
        assert got["tuition"] == ([] if sees_tuition else None)


# ---------------------------------------------------------------- staff logins and the treasurer


async def login(client, user, **extra):
    return await client.post(f"{V1}/auth/login", json={"email": user.email, "password": f.PASSWORD, **extra})


async def last_code():
    return (await f.outbox("login_code"))[-1]["params"]["code"]


@pytest.mark.parametrize("role", [Role.PRINCIPAL, Role.MANAGEMENT, Role.TREASURER])
async def test_staff_need_the_emailed_code(client, role, frozen_clock):
    user = await f.create_user(role)
    r = await login(client, user)
    assert r.status_code == 403 and r.json()["error"]["code"] == "CODE_REQUIRED" and not r.cookies
    await login(client, user)  # asking again at once doesn't send another
    assert len(await f.outbox("login_code")) == 1
    code = await last_code()
    wrong = "000000" if code != "000000" else "111111"
    assert (await login(client, user, code=wrong)).json()["error"]["code"] == "INVALID_CODE"
    r = await login(client, user, code=code)
    assert r.status_code == 200 and r.cookies
    assert (await login(client, user, code=code)).status_code == 400  # single use


async def test_the_code_is_sent_only_after_the_right_password(client):
    user = await f.create_user(Role.PRINCIPAL)
    r = await client.post(f"{V1}/auth/login", json={"email": user.email, "password": "wrong", "code": "123456"})
    assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"
    assert await f.outbox("login_code") == []
    assert (await login(client, await f.create_user(Role.TEACHER))).status_code == 200


async def test_code_guessing_is_limited(client):
    user = await f.create_user(Role.PRINCIPAL)
    await login(client, user)
    code = await last_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        await login(client, user, code=wrong)
    assert (await login(client, user, code=code)).json()["error"]["code"] == "INVALID_CODE"


async def test_treasurer_cannot_change_fees_or_amounts(app):
    async with await f.login(app, await f.create_user(Role.TREASURER)) as c:
        assert (await c.get(f"{V1}/tuition/report")).status_code == 200
        assert (await c.put(f"{V1}/tuition/settings", json={})).status_code == 403
        assert (await c.patch(f"{V1}/tuition/charges/1", json={"amount_cents": 0})).status_code == 403
        assert (await c.get(f"{V1}/admin/users")).status_code == 403
