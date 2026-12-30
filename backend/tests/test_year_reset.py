"""The yearly reset: PDF saved first, then a clean slate; Principal only, and only when confirmed."""

import pytest
from sqlalchemy import func, select

from app.db.session import get_db
from app.models import archives_t, attendance_t, classes_t, enrollments_t, students_t, users_t, waitlist_t
from app.models.enums import Role
from app.services.engine import year
from app.services.engine.tx import engine_tx
from app.services.queries.report import enrollment_report
from app.services.report_pdf import _rows
from tests import factories as f

V1 = "/api/v1"


async def count(table) -> int:
    async with get_db().sessionmaker() as session:
        return (await session.execute(select(func.count()).select_from(table))).scalar_one()


async def busy_year(app):
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(name="القرآن Qur'an", teacher=teacher, capacity=1)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    fam2, kid2 = await f.create_child()
    await f.join_waitlist(fam2, kid2, cls)
    async with await f.login(app, teacher) as c:
        body = {"marks": [{"student_id": kid, "status": "tardy"}]}
        await c.put(f"{V1}/attendance/classes/{cls}/days/2026-09-20", json=body)
    return cls, fam, kid


async def test_reset_saves_pdf_then_clears_the_year(app):
    cls, fam, kid = await busy_year(app)
    kept = {t.name: await count(t) for t in (students_t, classes_t)}
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        r = await c.post(f"{V1}/admin/year-reset", json={"confirm": True})
        assert r.status_code == 201
        archive = r.json()
        assert (archive["student_count"], archive["enrollment_count"]) == (1, 1)
        assert [a["id"] for a in (await c.get(f"{V1}/admin/archives")).json()] == [archive["id"]]
        pdf = await c.get(f"{V1}/admin/archives/{archive['id']}/pdf")
        assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    for table in (enrollments_t, waitlist_t, attendance_t):
        assert await count(table) == 0
    assert {t.name: await count(t) for t in (students_t, classes_t)} == kept
    await f.sign_up(fam, kid, cls)  # families can start again


async def test_reset_needs_the_principal_and_a_confirmation(app):
    await busy_year(app)
    async with await f.login(app, await f.create_user(Role.MANAGEMENT)) as c:
        assert (await c.post(f"{V1}/admin/year-reset", json={"confirm": True})).status_code == 403
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        for body in ({}, {"confirm": False}):
            assert (await c.post(f"{V1}/admin/year-reset", json=body)).status_code == 422
    assert await count(enrollments_t) == 1


async def test_nothing_is_cleared_if_the_pdf_fails(app, monkeypatch):
    await busy_year(app)
    principal = await f.create_user(Role.PRINCIPAL)

    def broken(*_):
        raise RuntimeError("no pdf")

    monkeypatch.setattr(year, "render_enrollment_pdf", broken)
    with pytest.raises(RuntimeError):
        async with engine_tx() as tx:
            await year.reset_year(tx, f.actor(principal))
    assert await count(enrollments_t) == 1 and await count(attendance_t) == 1 and await count(archives_t) == 0


async def test_report_lists_everyone_including_children_who_left(app):
    cls, fam, kid = await busy_year(app)
    enrollment = await f.enrollment_of(kid, cls)
    async with await f.login(app, fam) as c:
        await c.delete(f"{V1}/enrollments/{enrollment['id']}")  # the waitlisted child moves in
    async with get_db().sessionmaker() as session:
        report = await enrollment_report(session)
    rows = _rows(report["classes"][0], report["attendance"])
    assert [r[1] for r in rows] == ["Pending", "Left class"]
    assert rows[1][3:] == ("0", "1", "0", "0")


async def test_current_pdf_changes_nothing(app):
    await busy_year(app)
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        r = await c.get(f"{V1}/admin/enrollment.pdf")
    assert r.content.startswith(b"%PDF")
    assert await count(enrollments_t) == 1 and await count(archives_t) == 0
    assert await count(users_t) > 0
