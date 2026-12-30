"""Recording payments from an Excel list."""

import io

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select, update

from app.db.session import get_db
from app.models import payments_t, students_t, users_t
from app.models.enums import Role, TuitionPlan
from tests import factories as f
from tests.test_tuition import approved_family, at, charges_of, start  # noqa: F401

V1 = "/api/v1"
HEAD = (
    "Name of student",
    "Father\u2019s name",
    "Mother's name",
    "Mother's email",
    "Monthly or quarterly?",
    "Payment made?",
    "Method of payment",
    "Payment amount ($)",
    "Date paid",
    "For",
)


def sheet(*rows, head=HEAD) -> bytes:
    book = Workbook()
    for row in (head, *rows):
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def send(app, principal, content, **params):
    async with await f.login(app, principal) as c:
        r = await c.post(f"{V1}/tuition/import", content=content, params=params)
        return r.json()


async def count(table) -> int:
    async with get_db().sessionmaker() as session:
        return (await session.execute(select(func.count()).select_from(table))).scalar_one()


async def rename(family_id, *names):
    """Gives a family's children these names, in order."""
    async with get_db().sessionmaker() as session, session.begin():
        ids = (await session.execute(select(students_t.c.id).where(students_t.c.family_id == family_id))).scalars()
        for sid, (first, last) in zip(sorted(ids), names, strict=True):
            await session.execute(
                update(students_t).where(students_t.c.id == sid).values(first_name=first, last_name=last)
            )


async def test_a_look_changes_nothing_then_saving_records_once(app, at):  # noqa: F811
    principal, fam = await start(app, children=2)  # owes $90 for October
    await rename(fam.id, ("Zaid", "Ahmed"), ("Hana", "Ahmed"))
    file = sheet(
        ("Zaid Ahmed", "Omar Ahmed", "Fatima Ahmed", None, "Monthly", "Yes", "Zelle", 50, "10/01/2026", "October 2026"),
        ("Hana Ahmed", "Omar Ahmed", "Fatima Ahmed", None, "monthly", "yes", "Cash", "$40.00", None, None),
    )
    look = await send(app, principal, file)
    assert not look["saved"] and [(r["status"], r["amount_cents"]) for r in look["rows"]] == [
        ("recorded", 5000),
        ("recorded", 4000),
    ]
    assert await count(payments_t) == 0
    saved = await send(app, principal, file, save=True)
    assert (saved["recorded"], saved["recorded_cents"]) == (2, 9000)
    [charge] = await charges_of(app, fam)
    assert charge["status"] == "paid" and {p["method"] for p in charge["payments"]} == {"zelle", "cash"}
    again = await send(app, principal, file, save=True)
    assert {r["status"] for r in again["rows"]} == {"already"} and await count(payments_t) == 2
    async with await f.login(app, principal) as c:
        family = (await c.get(f"{V1}/tuition/report", params={"day": "2026-10-01"})).json()["charges"][0]["family"]
    assert (family["father"], family["mother"]) == ("Omar Ahmed", "Fatima Ahmed")


async def test_plan_changes_first_and_an_empty_amount_means_everything_owed(app, at):  # noqa: F811
    principal, fam = await start(app)
    await rename(fam.id, ("Zaid", "Ahmed"))
    row = ("Zaid Ahmed", None, None, None, "Quarterly", "Yes", "Venmo", None, None, None)
    [line] = (await send(app, principal, sheet(row), save=True))["rows"]
    assert (line["plan"], line["amount_cents"], line["method"]) == ("quarterly", 14000, "other")
    [charge] = await charges_of(app, fam)
    assert (charge["plan"], charge["status"]) == (TuitionPlan.QUARTERLY, "paid")


async def test_rows_that_cannot_be_used_say_why_and_the_rest_go_in(app, at):  # noqa: F811
    principal, one = await start(app)
    two = await approved_family(principal)
    three = await approved_family(principal)
    await rename(one.id, ("Sara", "Noor"))
    await rename(two.id, ("Sara", "Noor"))
    await rename(three.id, ("Yusuf", "Ali"))
    await send(app, principal, sheet(("Yusuf Ali",)))
    result = await send(
        app,
        principal,
        sheet(
            ("Sara Noor", None, None, None, None, "Yes", "Cash", 10, None, None),
            ("Sara Noor", None, None, one.email, None, "Yes", "Cash", 10, None, None),
            ("Nobody Here", None, None, None, None, "Yes", "Cash", 10, None, None),
            ("Yusuf Ali", None, None, None, None, "Yes", "Cash", 999, None, None),
            ("Yusuf Ali", None, None, None, None, "Yes", "Cash", 10, None, "March 2027"),
            ("Yusuf Ali", None, None, None, None, "Yes", "Cash", 10, "12/01/2026", None),
            ("Yusuf Ali", None, None, None, None, "maybe", "Cash", 10, None, None),
            ("Yusuf Ali", None, "Someone Else", None, None, "No", None, None, None, None),
        ),
        save=True,
    )
    assert [r["status"] for r in result["rows"]] == ["problem", "recorded", *["problem"] * 5, "unpaid"]
    words = ("More than one", None, "No child", "Only $", "no bill for March 2027", "future", "maybe", "Check it's")
    for line, word in zip(result["rows"], words, strict=True):
        assert (line["detail"] is None) if word is None else word in line["detail"]
    assert await count(payments_t) == 1 and (await charges_of(app, one))[0]["paid_cents"] == 1000


async def test_children_without_an_account_get_one_from_the_parents_email(app, at):  # noqa: F811
    principal, _ = await start(app)
    cls = await f.create_class()
    async with await f.login(app, principal) as c:
        kid = (await c.post(f"{V1}/admin/students", json={"first_name": "Musa", "last_name": "Khan"})).json()["id"]
        assert (await c.post(f"{V1}/admin/classes/{cls}/enrollments", json={"student_id": kid})).is_success
        # The list to fill in has the child, though nobody can be billed yet.
        book = load_workbook(io.BytesIO((await c.get(f"{V1}/tuition/payments.xlsx")).content)).active
        assert "Musa Khan" in [r[0].value for r in book.iter_rows(min_row=2)]
    without = ("Musa Khan", None, "Layla Khan", None, None, "Yes", "Check", None, None, None)
    [line] = (await send(app, principal, sheet(without), save=True))["rows"]
    assert line["status"] == "problem" and "parent's email" in line["detail"]
    before = await count(users_t)
    emails = len(await f.outbox())
    row = ("Musa Khan", None, "Layla Khan", "Layla@Example.com", None, "Yes", "Check", None, None, None)
    [line] = (await send(app, principal, sheet(row), save=True))["rows"]
    assert (line["status"], line["account"], line["parent"], line["amount_cents"]) == (
        "recorded",
        "created",
        "Layla Khan",
        5000,
    )
    assert await count(users_t) == before + 1 and len(await f.outbox()) == emails


async def test_the_downloaded_list_can_be_uploaded_as_it_is(app, at):  # noqa: F811
    principal, fam = await start(app, children=2)
    async with await f.login(app, principal) as c:
        content = (await c.get(f"{V1}/tuition/payments.xlsx", params={"day": "2026-10-01"})).content
    result = await send(app, principal, content, save=True)
    assert [r["status"] for r in result["rows"]] == ["unpaid", "unpaid"] and await count(payments_t) == 0
    book = load_workbook(io.BytesIO(content))
    ws = book.active
    head = [c.value for c in ws[1]]
    ws.cell(2, head.index("Paid") + 1).value = "Yes"
    ws.cell(2, head.index("Method") + 1).value = "Cash"
    out = io.BytesIO()
    book.save(out)
    result = await send(app, principal, out.getvalue(), save=True)
    assert result["recorded_cents"] == 9000 and (await charges_of(app, fam))[0]["status"] == "paid"


async def test_a_file_without_the_headings_or_fees_is_refused(app, at):  # noqa: F811
    principal = await f.create_user(Role.PRINCIPAL)
    assert (await send(app, principal, sheet(("x",), head=("Hello",))))["error"]["code"] == "NOTHING_TO_IMPORT"
    row = ("Zaid Ahmed", None, None, None, None, "Yes", "Cash", 5, None, None)
    assert (await send(app, principal, sheet(row)))["error"]["code"] == "NO_FEES"


async def test_money_beyond_a_settled_bill_is_pointed_out(app, at):  # noqa: F811
    principal, fam = await start(app, children=2)
    await rename(fam.id, ("Zaid", "Ahmed"), ("Hana", "Ahmed"))
    whole = ("Zaid Ahmed", None, None, None, None, "Yes", "Zelle", None, None, None)
    for amount, status in ((None, "already"), (25, "problem")):
        extra = ("Hana Ahmed", None, None, None, None, "Yes", "Check", amount, None, None)
        rows = (await send(app, principal, sheet(whole, extra)))["rows"]
        assert [r["status"] for r in rows] == ["recorded", status]
    assert "this $25.00 isn't recorded" in rows[1]["detail"]
