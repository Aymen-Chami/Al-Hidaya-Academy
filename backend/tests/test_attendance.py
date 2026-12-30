"""Attendance: who may see and edit what."""

from datetime import timedelta

from app.core import clock
from app.models.enums import Role
from app.services.engine import people
from app.services.engine.tx import engine_tx
from tests import factories as f

V1 = "/api/v1"
DAY = "2026-09-20"


def marks(**by_id):
    return {"marks": [{"student_id": int(k[1:]), "status": v} for k, v in by_id.items()]}


async def setup_class():
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(teacher=teacher)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    return teacher, cls, fam, kid


async def test_teacher_marks_changes_and_clears_attendance(app):
    teacher, cls, _, kid = await setup_class()
    url = f"{V1}/attendance/classes/{cls}"
    async with await f.login(app, teacher) as c:
        assert [x["id"] for x in (await c.get(f"{V1}/attendance/classes")).json()] == [cls]
        for status in ("on_time", "tardy", "absent", "other"):
            r = await c.put(f"{url}/days/{DAY}", json=marks(**{f"s{kid}": status}))
            assert r.status_code == 204
            assert (await c.get(url)).json()["records"] == [
                {"student_id": kid, "day": DAY, "status": status, "note": None}
            ]
        await c.put(f"{url}/days/{DAY}", json=marks(**{f"s{kid}": None}))
        assert (await c.get(url)).json()["records"] == []


async def test_teacher_cannot_reach_another_teachers_class(app):
    _, cls, _, kid = await setup_class()
    other = await f.create_user(Role.TEACHER)
    url = f"{V1}/attendance/classes/{cls}"
    async with await f.login(app, other) as c:
        assert (await c.get(f"{V1}/attendance/classes")).json() == []
        assert (await c.get(url)).status_code == 404
        assert (await c.put(f"{url}/days/{DAY}", json=marks(**{f"s{kid}": "absent"}))).status_code == 404


async def test_class_list_counts_marks_for_the_chosen_day(app):
    teacher, cls, _, kid = await setup_class()
    fam2, kid2 = await f.create_child()
    enrollment2 = await f.sign_up(fam2, kid2, cls)

    async def counts(c, day):
        (row,) = (await c.get(f"{V1}/attendance/classes", params={"day": day})).json()
        return row["marked_count"], row["student_count"]

    async with await f.login(app, teacher) as c:
        await c.put(
            f"{V1}/attendance/classes/{cls}/days/{DAY}", json=marks(**{f"s{kid}": "tardy", f"s{kid2}": "absent"})
        )
        assert await counts(c, DAY) == (2, 2)
        assert await counts(c, "2026-09-27") == (0, 2)
        async with await f.login(app, fam2) as family:
            await family.delete(f"{V1}/enrollments/{enrollment2}")
        assert await counts(c, DAY) == (1, 1)  # a child who left no longer counts


async def test_principal_and_management_edit_any_class(app):
    _, cls, _, kid = await setup_class()
    for role in (Role.PRINCIPAL, Role.MANAGEMENT):
        async with await f.login(app, await f.create_user(role)) as c:
            assert len((await c.get(f"{V1}/attendance/classes")).json()) == 1
            r = await c.put(f"{V1}/attendance/classes/{cls}/days/{DAY}", json=marks(**{f"s{kid}": "tardy"}))
            assert r.status_code == 204


async def test_students_outside_the_class_and_future_days_are_refused(app):
    teacher, cls, _, kid = await setup_class()
    _, outsider = await f.create_child()
    url = f"{V1}/attendance/classes/{cls}"
    future = (clock.utcnow() + timedelta(days=3)).date().isoformat()
    async with await f.login(app, teacher) as c:
        r = await c.put(f"{url}/days/{DAY}", json=marks(**{f"s{kid}": "on_time", f"s{outsider}": "on_time"}))
        assert r.json()["error"]["code"] == "NOT_IN_CLASS"
        assert (await c.get(url)).json()["records"] == []  # all or nothing
        r = await c.put(f"{url}/days/{future}", json=marks(**{f"s{kid}": "on_time"}))
        assert r.json()["error"]["code"] == "FUTURE_DATE"


async def test_other_can_say_why_and_only_staff_see_it(app):
    teacher, cls, fam, kid = await setup_class()
    url = f"{V1}/attendance/classes/{cls}"

    async def put(c, **mark):
        return await c.put(f"{url}/days/{DAY}", json={"marks": [{"student_id": kid, **mark}]})

    async with await f.login(app, teacher) as c:
        assert (await put(c, status="other", note="  Travel ")).status_code == 204
        assert (await c.get(url)).json()["records"][0]["note"] == "Travel"
        assert (await put(c, status="absent", note="Travel")).status_code == 422
        assert (await put(c, status="other", note="x" * 101)).status_code == 422
        async with await f.login(app, fam) as parent:
            assert (await parent.get(f"{V1}/me/attendance")).json() == []
        assert (await put(c, status="on_time")).status_code == 204  # the note goes with the mark
        assert (await c.get(url)).json()["records"][0]["note"] is None


async def test_parents_see_only_their_children_and_cannot_edit(app):
    teacher, cls, fam, kid = await setup_class()
    fam2, kid2 = await f.create_child()
    await f.sign_up(fam2, kid2, cls)
    async with await f.login(app, teacher) as c:
        url = f"{V1}/attendance/classes/{cls}/days"
        await c.put(f"{url}/{DAY}", json=marks(**{f"s{kid}": "tardy", f"s{kid2}": "absent"}))
        await c.put(f"{url}/2026-09-27", json=marks(**{f"s{kid}": "other"}))  # staff-only status
    async with await f.login(app, fam) as c:
        (child,) = (await c.get(f"{V1}/me/attendance")).json()
        assert child["student_id"] == kid
        assert [(r["day"], r["status"]) for r in child["records"]] == [(DAY, "tardy")]
        assert set(child["records"][0]) == {"day", "class_name", "period", "status"}
        r = await c.put(f"{V1}/attendance/classes/{cls}/days/{DAY}", json=marks(**{f"s{kid}": "on_time"}))
        assert r.status_code == 403


async def test_child_with_attendance_can_still_be_deleted(app):
    teacher, cls, fam, kid = await setup_class()
    async with await f.login(app, teacher) as c:
        await c.put(f"{V1}/attendance/classes/{cls}/days/{DAY}", json=marks(**{f"s{kid}": "tardy"}))
    async with engine_tx() as tx:
        await people.delete_student(tx, f.actor(fam), kid, as_staff=False)
