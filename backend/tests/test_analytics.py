"""The reports: report cards, learning, attendance by class, tuition ahead, and families."""

from datetime import date, timedelta

from sqlalchemy import update

from app.db.session import get_db
from app.models import skill_entries_t
from app.models.enums import Period, Role, TuitionPlan
from app.services.notify.scheduled import run_scheduled
from tests import factories as f
from tests.test_progress import setup_class
from tests.test_tuition import approved_family, at, charges_of, pay, save_fees, set_plan  # noqa: F401

V1 = "/api/v1"


async def analytics(app, user, **params):
    async with await f.login(app, user) as c:
        r = await c.get(f"{V1}/admin/analytics", params=params)
        assert r.status_code == 200, r.text
        assert (await c.get(f"{V1}/admin/reports.pdf")).content.startswith(b"%PDF")
        return r.json()


async def mark(app, teacher, cls, day, **statuses):
    marks = [{"student_id": int(k[1:]), "status": v} for k, v in statuses.items()]
    async with await f.login(app, teacher) as c:
        assert (await c.put(f"{V1}/attendance/classes/{cls}/days/{day}", json={"marks": marks})).is_success


async def test_report_cards_say_what_is_missing(app, at):  # noqa: F811
    at(2027, 2, 15)
    teacher, cls, _, kid = await setup_class()
    principal = await f.create_user(Role.PRINCIPAL)
    got = (await analytics(app, principal))["report_cards"]
    [row] = got["classes"]
    assert (got["number"], row["skills"], len(row["missing_levels"]), len(row["missing_comments"])) == (2, 0, 1, 1)
    async with await f.login(app, teacher) as c:
        skills = [
            (await c.post(f"{V1}/progress/classes/{cls}/skills", json={"name": n})).json()["id"] for n in ("A", "B")
        ]
        await c.post(f"{V1}/progress/skills/{skills[0]}/levels", json={"student_id": kid, "level": 2})
        await c.post(f"{V1}/progress/classes/{cls}/students/{kid}/comments", json={"body": "Good"})
    [row] = (await analytics(app, principal))["report_cards"]["classes"]
    assert (len(row["missing_levels"]), row["missing_comments"]) == (1, [])  # B has no level yet
    async with await f.login(app, teacher) as c:
        await c.post(f"{V1}/progress/skills/{skills[1]}/levels", json={"student_id": kid, "level": 2})
    assert (await analytics(app, principal))["report_cards"]["classes"][0]["missing_levels"] == []
    first = (await analytics(app, principal, quarter=1))["report_cards"]
    assert first["number"] == 1 and len(first["classes"][0]["missing_levels"]) == 1
    at(2027, 4, 2)  # a new quarter: last quarter's cards are the ones being finished
    got = (await analytics(app, principal))["report_cards"]
    assert got["number"] == 2 and [q["number"] for q in got["quarters"]] == [1, 2, 3]
    at(2027, 5, 2)
    got = (await analytics(app, principal))["report_cards"]
    assert got["number"] == 3 and len(got["classes"][0]["missing_comments"]) == 1


async def test_learning_counts_levels_and_finds_who_has_not_moved(app, at):  # noqa: F811
    at(2027, 2, 15)
    teacher, cls, _, kid = await setup_class()
    others = []
    for _ in range(2):
        fam, other = await f.create_child()
        await f.sign_up(fam, other, cls)
        others.append(other)
    async with await f.login(app, teacher) as c:
        skill = (await c.post(f"{V1}/progress/classes/{cls}/skills", json={"name": "Reading"})).json()["id"]
        for student, level in ((kid, 1), (others[0], 1), (others[0], 3)):
            await c.post(f"{V1}/progress/skills/{skill}/levels", json={"student_id": student, "level": level})
    principal = await f.create_user(Role.PRINCIPAL)
    [row] = (await analytics(app, principal))["learning"]
    assert (row["counts"], len(row["unset"]), row["unchanged"]) == ([1, 0, 1, 0], 1, [])
    async with get_db().sessionmaker() as session, session.begin():
        t = skill_entries_t.c
        old = update(skill_entries_t).where(t.student_id == kid).values(created_at=t.created_at - timedelta(days=61))
        await session.execute(old)
    [row] = (await analytics(app, principal))["learning"]
    assert len(row["unchanged"]) == 1


async def test_attendance_is_compared_with_last_quarter(app, at):  # noqa: F811
    at(2027, 2, 15)
    teacher, cls, _, kid = await setup_class()
    for day in ("2026-12-06", "2026-12-13", "2026-12-20"):
        await mark(app, teacher, cls, day, **{f"s{kid}": "on_time"})
    for day, status in (("2027-01-10", "tardy"), ("2027-01-17", "absent"), ("2027-01-24", "absent")):
        await mark(app, teacher, cls, day, **{f"s{kid}": status})
    got = await analytics(app, await f.create_user(Role.MANAGEMENT))
    [row], [period] = got["attendance"]["classes"], got["attendance"]["periods"]
    assert (row["rate"], row["last_rate"], row["days"], row["slipping"]) == (33, 100, 3, True)
    assert len(row["low"]) == 1 and "(33%)" in row["low"][0] and period["rate"] == 33
    assert got["tuition"] is None and got["families"]["feedback"] is None


async def test_the_forecast_is_what_gets_billed(app, at):  # noqa: F811
    """Every kind of family, looked at in January, then billed month by month until April."""
    at(2027, 1, 20)
    principal = await f.create_user(Role.PRINCIPAL)
    fams = [await approved_family(principal, n) for n in (1, 2, 5, 2)]
    await save_fees(app, principal, first_month="2027-01-01", last_month="2027-05-01", free_from_child=4)
    await set_plan(principal, fams[1], TuitionPlan.QUARTERLY)
    async with await f.login(app, principal) as c:
        families = (await c.get(f"{V1}/tuition/families")).json()["families"]
        mixed = next(x for x in families if x["id"] == fams[3].id)["children"]
        await c.put(f"{V1}/tuition/students/{mixed[1]['id']}/plan", json={"plan": "quarterly"})
    await pay(app, principal, (await charges_of(app, fams[0]))[0], 5000, paid_on="2027-01-20")
    got = (await analytics(app, principal))["tuition"]
    assert got["free_children"] == 2
    for day in (date(2027, 2, 1), date(2027, 3, 1), date(2027, 4, 1)):
        at(day.year, day.month, day.day)
        await run_scheduled()
    billed: dict = {}
    for fam in fams:
        for c in await charges_of(app, fam):
            key = (c["due_date"][:7], c["plan"])
            billed[key] = billed.get(key, 0) + c["amount_cents"]
    months = {m["month"][:7]: (m["monthly_cents"], m["quarterly_cents"]) for m in got["months"]}
    assert list(months) == ["2027-01", "2027-02", "2027-03", "2027-04"]
    for month, amounts in months.items():
        assert amounts == (billed.get((month, "monthly"), 0), billed.get((month, "quarterly"), 0)), month
    assert months["2027-04"][1] > 0


async def test_paid_on_time_and_discounts(app, at):  # noqa: F811
    at(2026, 9, 25)
    principal = await f.create_user(Role.PRINCIPAL)
    one, two = await approved_family(principal, 1), await approved_family(principal, 2)
    await save_fees(app, principal, first_month="2026-10-01")
    await pay(app, principal, (await charges_of(app, one))[0], 5000, paid_on="2026-09-25")
    at(2026, 10, 9)
    await pay(app, principal, (await charges_of(app, two))[0], 9000, paid_on="2026-10-09")
    got = (await analytics(app, principal))["tuition"]
    assert (got["due_bills"], got["paid_on_time"], got["discount_cents"]) == (2, 1, 1000)


async def test_families_who_are_not_set_up(app, at):  # noqa: F811
    principal = await f.create_user(Role.PRINCIPAL)
    parent = await f.create_user(Role.FAMILY)
    async with await f.login(app, principal) as c:
        body = {"email": "new@example.com", "first_name": "New", "last_name": "Parent", "role": "family"}
        assert (await c.post(f"{V1}/admin/users", json=body)).is_success
    await f.create_child()
    async with await f.login(app, parent) as c:
        body = {"kind": "school", "subject": "Feedback: This app", "body": "Nice"}
        thread = (await c.post(f"{V1}/messages", json=body)).json()["id"]
    got = (await analytics(app, principal))["families"]
    assert got["not_signed_up"] == ["New Parent (new@example.com)"]
    assert got["no_child"] == [f"{parent.first_name} {parent.last_name} ({parent.email})"]
    assert len(got["no_class"]) == 1 and got["parents"] == 3
    assert got["feedback"] == [{"topic": "This app", "count": 1, "waiting": 1}]
    async with await f.login(app, principal) as c:
        assert (await c.post(f"{V1}/messages/{thread}/replies", json={"body": "Thank you"})).is_success
    assert (await analytics(app, principal))["families"]["feedback"][0]["waiting"] == 0


async def test_the_report_card_has_a_section_for_every_class(app):
    teacher, cls, fam, kid = await setup_class()
    second = await f.create_class(period=Period.YEAR)
    await f.sign_up(fam, kid, second)
    await analytics(app, await f.create_user(Role.PRINCIPAL))
    async with await f.login(app, teacher) as c:
        skill = (await c.post(f"{V1}/progress/classes/{cls}/skills", json={"name": "Reading"})).json()["id"]
        await c.post(f"{V1}/progress/skills/{skill}/levels", json={"student_id": kid, "level": 2})
        await c.post(f"{V1}/progress/classes/{cls}/students/{kid}/comments", json={"body": "Good"})
        await c.post(f"{V1}/progress/classes/{cls}/skills", json={"name": "Writing"})
        mine = (await c.get(f"{V1}/students/{kid}/report")).json()
        pdf = await c.get(f"{V1}/progress/classes/{cls}/reports.pdf")
        assert pdf.content.startswith(b"%PDF")
        assert (await c.get(f"{V1}/progress/classes/{second}/reports.pdf")).status_code == 404
    async with await f.login(app, fam) as c:
        whole = (await c.get(f"{V1}/students/{kid}/report")).json()
        assert (await c.get(f"{V1}/students/{kid}/report.pdf")).content.startswith(b"%PDF")
        assert (await c.get(f"{V1}/progress/classes/{cls}/reports.pdf")).status_code == 403
    assert [x["id"] for x in mine["classes"]] == [cls] and [x["id"] for x in whole["classes"]] == [cls, second]
    first, empty = whole["classes"]
    assert [(s["name"], len(s["history"])) for s in first["skills"]] == [("Reading", 1), ("Writing", 0)]
    assert first["comments"][0]["body"] == "Good" and (empty["skills"], empty["comments"]) == ([], [])
