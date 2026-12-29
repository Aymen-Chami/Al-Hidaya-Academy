"""The quarterly attendance report: who may get it, what it includes, and the arithmetic."""

from datetime import date

from app.db.session import get_db
from app.models.enums import AttendanceStatus as S
from app.models.enums import Role
from app.services.attendance_pdf import attendance_rate, count_marks, render_attendance_pdf
from app.services.queries.attendance import attendance_report
from tests import factories as f

V1 = "/api/v1"
Q1 = {"start": "2026-09-01", "end": "2026-12-31", "quarter": 1}


async def marked_class(app, days=("2026-09-20",)):
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(teacher=teacher)
    fam, kid = await f.create_child()
    enrollment = await f.sign_up(fam, kid, cls)
    async with await f.login(app, teacher) as c:
        for day in days:
            body = {"marks": [{"student_id": kid, "status": "tardy"}]}
            await c.put(f"{V1}/attendance/classes/{cls}/days/{day}", json=body)
    return teacher, cls, fam, enrollment


async def report(**kwargs):
    async with get_db().sessionmaker() as session:
        return await attendance_report(
            session, **{"start": date(2026, 9, 1), "end": date(2026, 12, 31), "teacher_id": None, **kwargs}
        )


async def test_only_marks_inside_the_dates_are_included(app):
    await marked_class(app, ("2026-08-31", "2026-09-01", "2026-12-20"))
    (cls,) = await report()
    assert cls["days"] == [date(2026, 9, 1), date(2026, 12, 20)]
    assert await report(start=date(2026, 10, 1), end=date(2026, 11, 1)) == []


async def test_reasons_for_other_are_listed(app):
    teacher, cls, _, _ = await marked_class(app)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    async with await f.login(app, teacher) as c:
        body = {"marks": [{"student_id": kid, "status": "other", "note": "Snow day \u2744"}]}
        assert (await c.put(f"{V1}/attendance/classes/{cls}/days/2026-09-20", json=body)).status_code == 204
        assert (await c.get(f"{V1}/attendance/report.pdf", params=Q1)).content.startswith(b"%PDF")
    ((why, names),) = (await report())[0]["notes"].items()
    assert why == (date(2026, 9, 20), "Snow day \u2744") and len(names) == 1


async def test_teachers_report_covers_only_their_classes(app):
    teacher, cls, _, _ = await marked_class(app)
    _, other_cls, _, _ = await marked_class(app)
    assert len(await report()) == 2
    assert len(await report(teacher_id=teacher.id)) == 1
    async with await f.login(app, teacher) as c:
        r = await c.get(f"{V1}/attendance/report.pdf", params={**Q1, "class_id": cls})
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
        assert (await c.get(f"{V1}/attendance/report.pdf", params={**Q1, "class_id": other_cls})).status_code == 404


async def test_children_who_left_stay_in_the_report(app):
    _, _, fam, enrollment = await marked_class(app)
    async with await f.login(app, fam) as c:
        await c.delete(f"{V1}/enrollments/{enrollment}")
    (cls,) = await report()
    assert [s["left"] for s in cls["students"]] == [True]


async def test_bad_ranges_are_refused(app):
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        for start, end in (("2026-12-31", "2026-09-01"), ("2024-01-01", "2026-01-01")):
            r = await c.get(f"{V1}/attendance/report.pdf", params={"start": start, "end": end})
            assert r.json()["error"]["code"] == "INVALID_RANGE"


def test_rate_ignores_other_days():
    assert attendance_rate(count_marks([S.ON_TIME, S.TARDY, S.ABSENT, S.OTHER])) == "67%"
    assert attendance_rate(count_marks([S.OTHER])) == "–"


def test_long_ranges_and_empty_reports_render():
    days = [date(2026, 9, d) for d in range(1, 31)]
    student = {"first_name": "علي", "last_name": "Test", "left": False, "marks": dict.fromkeys(days, S.ON_TIME)}
    cls = {"name": "Qur'an", "period": "1", "teacher": None, "days": days, "notes": {}, "students": [student]}
    for classes in ([], [cls], [cls, cls]):
        assert render_attendance_pdf(classes, start=days[0], end=days[-1], quarter=None).startswith(b"%PDF")
