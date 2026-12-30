"""Importing the attendance workbook."""

import io
from datetime import datetime

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.db.session import get_db
from app.models import attendance_t, students_t, users_t
from app.models.enums import Period, Role
from app.services.attendance_xlsx import split_name
from app.services.engine.imports import similar_names
from tests import factories as f

V1 = "/api/v1"
D1, D2 = datetime(2026, 9, 20), datetime(2026, 9, 27)


def workbook(*sheets) -> bytes:
    book = Workbook()
    book.remove(book.active)
    for title, rows, hidden in sheets:
        ws = book.create_sheet(title)
        for row in rows:
            ws.append(row)
        for n in hidden:
            ws.row_dimensions[n].hidden = True
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


AMAL = (
    "Amal ",
    [
        ["Sunday School Attendance"],
        ["Period 1", D1, D2],
        ["Zaid  Ahmed", "On Time", "tardy "],
        ["Mary Ann Lee", "Absent", None],
        ["Gone Child", "Absent", "Absent"],
        [None, 1, 2],
        ["Transition", "10:50"],
        ["Period 2", D1, D2],
        ["Zaid Ahmed", "Other", "Sick"],
        ["Mono", "On Time", "On Time"],
    ],
    [5],
)


async def preview(c, content):
    return await c.post(f"{V1}/admin/import/preview", content=content)


async def marks():
    async with get_db().sessionmaker() as session:
        rows = await session.execute(
            select(students_t.c.first_name, attendance_t.c.day, attendance_t.c.status).join(
                students_t, students_t.c.id == attendance_t.c.student_id
            )
        )
        return {(r.first_name, r.day.day, r.status.value) for r in rows}


async def test_preview_then_import_and_again(app):
    teacher = await f.create_user(Role.TEACHER, first_name="Amal")
    cls = await f.create_class(teacher=teacher)
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, principal) as c:
        got = (await preview(c, workbook(AMAL))).json()
        assert [(t["sheet"], t["period"], t["class_id"]) for t in got["tables"]] == [
            ("Amal", "1", cls),
            ("Amal", "2", None),
        ]
        assert got["hidden_rows"] == 1 and got["unknown_marks"] == {"Sick": 1}
        assert [s["last_name"] for s in got["tables"][0]["students"]] == ["Ahmed", "Lee"]

        result = (await c.post(f"{V1}/admin/import", json={"tables": got["tables"]})).json()
        assert result == {
            "classes_created": 1,
            "students_created": 3,
            "enrolled": 4,
            "marks_added": 6,
            "skipped": [],
        }
        classes = (await c.get(f"{V1}/admin/classes")).json()
        made = next(x for x in classes if x["id"] != cls)
        assert (made["name"], made["teacher"]["id"], made["published"]) == ("Amal, Period 2", teacher.id, False)
        assert ("Mary Ann", 20, "absent") in await marks() and ("Zaid", 27, "tardy") in await marks()

        # A mark changed in the app survives a second import, which adds nothing.
        kid = next(s["student_id"] for s in made["roster"] if s["first_name"] == "Zaid")
        body = {"marks": [{"student_id": kid, "status": "tardy"}]}
        await c.put(f"{V1}/attendance/classes/{made['id']}/days/2026-09-20", json=body)
        again = (await preview(c, workbook(AMAL))).json()
        assert {s["state"] for t in again["tables"] for s in t["students"]} == {"known"}
        result = (await c.post(f"{V1}/admin/import", json={"tables": again["tables"]})).json()
        assert (result["students_created"], result["enrolled"], result["marks_added"]) == (0, 0, 0)
        assert ("Zaid", 20, "tardy") in await marks()
    assert await f.outbox() == []


async def test_marks_on_a_day_off_are_left_out(app):
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        off = {"kind": "no_class", "title": "Eid", "first_day": "2026-09-27", "last_day": "2026-09-27"}
        assert (await c.post(f"{V1}/calendar/events", json=off)).status_code == 201
        tables = (await preview(c, workbook(AMAL))).json()["tables"][:1]
        result = (await c.post(f"{V1}/admin/import", json={"tables": tables})).json()
    assert {day for _, day, _ in await marks()} == {20}
    assert result["skipped"] == ["September 27: no class that day (Eid)."]


async def test_students_who_cannot_be_enrolled_are_reported(app):
    full = await f.create_class(capacity=1)
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        tables = (await preview(c, workbook(AMAL))).json()["tables"][:1]
        result = (await c.post(f"{V1}/admin/import", json={"tables": [{**tables[0], "class_id": full}]})).json()
        assert result["enrolled"] == 1 and len(result["skipped"]) == 1 and "full" in result["skipped"][0]
        wrong = await f.create_class(period=Period.THREE)
        r = await c.post(f"{V1}/admin/import", json={"tables": [{**tables[0], "class_id": wrong}]})
        assert r.json()["error"]["code"] == "WRONG_PERIOD"


@pytest.mark.parametrize("content", [b"", b"not a spreadsheet", b"PK\x03\x04broken"])
async def test_other_files_are_refused(app, content):
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        assert (await preview(c, content)).json()["error"]["code"] == "UNREADABLE_FILE"
        r = await preview(c, workbook(("Notes", [["Hello"]], [])))
        assert r.json()["error"]["code"] == "NOTHING_TO_IMPORT"
        assert (await preview(c, b"x" * (5 * 1024 * 1024 + 1))).json()["error"]["code"] == "FILE_TOO_LARGE"
    async with get_db().sessionmaker() as session:
        assert (await session.execute(select(func.count()).select_from(users_t))).scalar_one() == 1


def test_similar_names_are_pointed_out():
    names = {"Yusuf Karim", "Yousuf Karim", "Zaid Ahmed"}
    assert similar_names(names) == [["Yousuf Karim", "Yusuf Karim"]]


def test_split_name():
    assert split_name("Mary Ann Lee") == ("Mary Ann", "Lee")
    assert split_name("Mono") == ("Mono", "(last name?)")
