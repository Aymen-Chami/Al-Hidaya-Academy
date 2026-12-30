"""The student list in Excel: downloading it, uploading it again, and what the reset keeps."""

import io

from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select

from app.db.session import get_db
from app.models import attendance_t, enrollments_t, students_t
from app.models.enums import Period, Role
from tests import factories as f

V1 = "/api/v1"


async def count(table) -> int:
    async with get_db().sessionmaker() as session:
        return (await session.execute(select(func.count()).select_from(table))).scalar_one()


def rows(content: bytes, sheet: str = "Students") -> list[dict]:
    head, *body = load_workbook(io.BytesIO(content))[sheet].iter_rows(values_only=True)
    return [dict(zip(head, r, strict=True)) for r in body]


def student_list(*data, head=("First name", "Last name", "Class", "Period", "Parent email")) -> bytes:
    book = Workbook()
    for row in (head, *data):
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


async def upload(c, content, **changes):
    got = (await c.post(f"{V1}/admin/import/preview", content=content)).json()
    groups = [{**g, **changes} for g in got["groups"]]
    return got, (await c.post(f"{V1}/admin/import/students", json={"groups": groups})).json()


async def child(first: str):
    async with get_db().sessionmaker() as session:
        return (await session.execute(select(students_t).where(students_t.c.first_name == first))).all()


async def test_reset_keeps_an_excel_copy_that_can_bring_the_year_back(app):
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(name="Qur'an: level 1/2", teacher=teacher, capacity=1)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    waiting, kid2 = await f.create_child()
    await f.join_waitlist(waiting, kid2, cls)
    async with await f.login(app, teacher) as c:
        marks = [{"student_id": kid, "status": "other", "note": "Travel"}]
        assert (await c.put(f"{V1}/attendance/classes/{cls}/days/2026-09-20", json={"marks": marks})).is_success
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        now = (await c.get(f"{V1}/admin/students.xlsx")).content
        assert {(r["Parent email"], r["Status"], r["Other"]) for r in rows(now)} == {
            (fam.email, "Pending", 1),
            (waiting.email, "Waitlist 1", 0),
        }
        archive = (await c.post(f"{V1}/admin/year-reset", json={"confirm": True})).json()
        assert archive["has_excel"] and (await c.get(f"{V1}/admin/archives")).json()[0]["has_excel"]
        r = await c.get(f"{V1}/admin/archives/{archive['id']}/xlsx")
        assert ".xlsx" in r.headers["content-disposition"] and rows(r.content) == rows(now)
        assert (await count(enrollments_t), await count(attendance_t)) == (0, 0)

        got, result = await upload(c, r.content)
        assert got["without_class"] == 1 and [g["class_id"] for g in got["groups"]] == [cls, None]
        assert result == {"classes_created": 0, "students_created": 0, "enrolled": 1, "linked": 0, "skipped": []}
        # The attendance sheets can be brought back too.
        assert [t["class_id"] for t in got["tables"]] == [None]  # Excel can't hold this name, so it's chosen by hand
        tables = [{**t, "class_id": cls} for t in got["tables"]]
        again = (await c.post(f"{V1}/admin/import", json={"tables": tables})).json()
        assert (again["marks_added"], again["enrolled"], again["skipped"]) == (1, 0, [])


async def test_a_list_adds_children_links_parents_and_can_be_uploaded_twice(app):
    parent = await f.create_user(email="mum@example.com")
    cls = await f.create_class(name="Arabic")
    content = student_list(
        ("Zaid", "Ahmed", "arabic", "Period 1", " Mum@Example.com "),
        ("Zaid", "Ahmed", "Fiqh", 2, "mum@example.com"),
        ("Zaid", "Ahmed", "Arabic", "1", "other@example.com"),  # another child with the same name
        ("Omar", "Ali", "", "", ""),
        ("", "", "", "", ""),
    )
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        got, result = await upload(c, content)
        assert [(g["class_name"], g["period"], g["class_id"], len(g["students"])) for g in got["groups"]] == [
            ("arabic", "1", cls, 2),
            ("Fiqh", "2", None, 1),
            ("", None, None, 1),
        ]
        assert result == {"classes_created": 1, "students_created": 3, "enrolled": 3, "linked": 1, "skipped": []}
        assert sorted(s.family_id or 0 for s in await child("Zaid")) == [0, parent.id]
        made = next(x for x in (await c.get(f"{V1}/admin/classes")).json() if x["name"] == "Fiqh")
        assert not made["published"] and made["roster"][0]["status"] == "approved"

        # The second Zaid has no account yet, so his row still finds him.
        _, result = await upload(c, content)
        assert (result["students_created"], result["enrolled"], result["classes_created"]) == (0, 0, 0)
    assert await f.outbox() == []


async def test_a_name_in_another_family_is_never_guessed(app):
    fam, kid = await f.create_child()
    mine = next(s for s in await everyone() if s.id == kid)
    await f.create_user(email="stranger@example.com")
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        content = student_list((mine.first_name, mine.last_name, "", "", "stranger@example.com"))
        got, result = await upload(c, content)
        assert got["groups"][0]["students"][0]["state"] == "other_family"
        assert result["students_created"] == 0 and "another parent" in result["skipped"][0]
    assert next(s for s in await everyone() if s.id == kid).family_id == fam.id


async def everyone():
    async with get_db().sessionmaker() as session:
        return (await session.execute(select(students_t))).all()


async def test_full_classes_and_missing_periods(app):
    full = await f.create_class(name="Seerah", capacity=1, period=Period.THREE)
    two = student_list(("A", "One", "Seerah", "3", ""), ("B", "Two", "Seerah", "3", ""))
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        got, result = await upload(c, two)
        assert got["groups"][0]["class_id"] == full
        assert result["enrolled"] == 1 and "full" in result["skipped"][0]
        before = await count(students_t)
        _, refused = await upload(c, student_list(("C", "Three", "Tajweed", "", "")))
        assert refused["error"]["code"] == "NO_PERIOD" and await count(students_t) == before


async def test_names_are_never_formulas_and_the_blank_file_has_the_headings(app):
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        await upload(c, student_list(("+1", "=HYPERLINK(1)", "", "", "")))  # openpyxl writes this one as a formula
        async with get_db().sessionmaker() as session, session.begin():
            await session.execute(students_t.update().values(last_name="=1+1"))
        book = load_workbook(io.BytesIO((await c.get(f"{V1}/admin/students.xlsx")).content))
        cell = book["Students"]["B2"]
        assert (cell.value, cell.data_type) == ("=1+1", "s")
        blank = (await c.get(f"{V1}/admin/students.xlsx", params={"blank": True})).content
        assert rows(blank) == [] and load_workbook(io.BytesIO(blank))["Students"]["E1"].value == "Parent email"
        r = await c.post(f"{V1}/admin/import/preview", content=blank)
        assert r.json()["error"]["code"] == "NOTHING_TO_IMPORT"


async def test_children_with_the_same_name_come_back_as_themselves(app):
    cls = await f.create_class()
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        for _ in range(2):  # no parent account, so only the number tells them apart
            await c.post(f"{V1}/admin/students", json={"first_name": "Sara", "last_name": "Noor"})
        ids = sorted(s.id for s in await child("Sara"))
        assert len(ids) == 2
        assert (await c.post(f"{V1}/admin/classes/{cls}/enrollments", json={"student_id": ids[1]})).is_success
        content = (await c.get(f"{V1}/admin/students.xlsx")).content
        assert [r["Student no."] for r in rows(content) if r["Class"]] == [ids[1]]
        await c.post(f"{V1}/admin/year-reset", json={"confirm": True})
        _, result = await upload(c, content)
        assert (result["students_created"], result["enrolled"], result["skipped"]) == (0, 1, [])
        roster = next(x for x in (await c.get(f"{V1}/admin/classes")).json() if x["id"] == cls)["roster"]
        assert [s["student_id"] for s in roster] == [ids[1]]
