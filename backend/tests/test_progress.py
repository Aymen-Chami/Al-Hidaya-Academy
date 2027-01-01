"""Stars, points, comments and levels: the arithmetic, and who may see or change them."""

from datetime import UTC, datetime

from sqlalchemy import insert

from app.db.session import get_db
from app.models import stars_t
from app.models.enums import Period, Role
from tests import factories as f

V1 = "/api/v1"


async def setup_class():
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(teacher=teacher)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    return teacher, cls, fam, kid


async def give(c, cls, kid, stars, reason="respect"):
    body = {"stars": stars, "reason": reason}
    return (await c.post(f"{V1}/progress/classes/{cls}/students/{kid}/stars", json=body)).json()


async def redeem(c, cls, kid, points):
    body = {"points": points, "prize": "Sticker book"}
    return await c.post(f"{V1}/progress/classes/{cls}/students/{kid}/redemptions", json=body)


async def report(c, kid, **params):
    r = await c.get(f"{V1}/students/{kid}/report", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_five_stars_make_a_point_and_prizes_use_points(app):
    teacher, cls, fam, kid = await setup_class()
    async with await f.login(app, teacher) as c:
        await give(c, cls, kid, 4)
        assert (await redeem(c, cls, kid, 1)).json()["error"]["code"] == "NOT_ENOUGH_POINTS"
        last = await give(c, cls, kid, 5, "excellence")
        await give(c, cls, kid, 3)
        assert (await redeem(c, cls, kid, 2)).status_code == 201
        assert (await redeem(c, cls, kid, 1)).json()["error"]["code"] == "NOT_ENOUGH_POINTS"
        # Stars whose points are spent can't be taken back.
        r = await c.delete(f"{V1}/progress/entries/stars/{last['id']}")
        assert r.json()["error"]["code"] == "POINTS_ALREADY_USED"
    async with await f.login(app, fam) as c:
        points = (await report(c, kid))["points"]
    assert points == {"stars": 12, "points_earned": 2, "points_used": 2, "points_left": 0}


async def test_stars_per_value_this_week_and_this_year(app, frozen_clock):
    def at(month, day):
        frozen_clock.now = datetime(2026, month, day, 20, tzinfo=UTC)

    at(10, 4)
    teacher, cls, fam, kid = await setup_class()
    async with await f.login(app, teacher) as c:
        await give(c, cls, kid, 2, "grace")
        at(10, 18)
        await give(c, cls, kid, 1, "grace")
        await give(c, cls, kid, 3, "patience")
        body = {"student_ids": [kid], "stars": 1, "reason": "behavior"}
        assert (await c.post(f"{V1}/progress/classes/{cls}/stars", json=body)).status_code == 422  # not a value
        _, elsewhere = await f.create_child()
        both = {"student_ids": [kid, elsewhere], "stars": 1, "reason": "grace"}
        assert (await c.post(f"{V1}/progress/classes/{cls}/stars", json=both)).status_code == 404
        (row,) = (await c.get(f"{V1}/progress/classes/{cls}")).json()["students"]
        assert (row["stars"], row["stars_week"]) == (6, 4)
    async with get_db().sessionmaker() as session:  # from before the values
        old = {"student_id": kid, "class_id": cls, "stars": 5, "reason": "classwork", "created_by": teacher.id}
        await session.execute(insert(stars_t).values(**old, created_at=datetime(2026, 10, 11, 20, tzinfo=UTC)))
        await session.commit()
    async with await f.login(app, fam) as c:
        got = (await report(c, kid))["growth"]
        assert (got["week"], got["year"], got["other"]) == (4, 11, 5)
        assert [v["value"][0] for v in got["values"]] == list("grrepb")
        assert got["values"][0] == {"value": "grace", "home": 0, "week": 1, "stars": 3, "year": 3}
        assert [(w["sunday"][5:], w["stars"], w["total"]) for w in got["weeks"]] == [
            ("10-04", 2, 2),
            ("10-11", 5, 7),
            ("10-18", 4, 11),
        ]
        assert (await c.get(f"{V1}/students/{kid}/report.pdf")).content.startswith(b"%PDF")


async def test_parent_reads_everything_about_their_child_but_changes_nothing(app):
    teacher, cls, fam, kid = await setup_class()
    async with await f.login(app, teacher) as c:
        skill = (await c.post(f"{V1}/progress/classes/{cls}/skills", json={"name": "Memorization"})).json()["id"]
        for level in (1, 3):
            await c.post(f"{V1}/progress/skills/{skill}/levels", json={"student_id": kid, "level": level})
        comment = f"{V1}/progress/classes/{cls}/students/{kid}/comments"
        await c.post(comment, json={"body": "Reads beautifully."})
        marks = {"marks": [{"student_id": kid, "status": "on_time"}]}
        await c.put(f"{V1}/attendance/classes/{cls}/days/2026-09-20", json=marks)
        sheet = (await c.get(f"{V1}/progress/classes/{cls}")).json()
    assert sheet["students"][0]["levels"] == [{"skill_id": skill, "level": 3}]
    async with await f.login(app, fam) as c:
        got = await report(c, kid, start="2026-09-01", end="2027-08-31")
        assert [h["level"] for h in got["skills"][0]["history"]] == [1, 3]
        assert got["comments"][0]["body"] == "Reads beautifully." and got["attendance"]["rate"] == 100
        assert not got["comments"][0]["can_undo"]
        assert (await c.post(comment, json={"body": "x"})).status_code == 403
        assert (await c.get(f"{V1}/students/{kid}/report.pdf")).content.startswith(b"%PDF")


async def test_strangers_see_nothing(app):
    _, cls, _, kid = await setup_class()
    for role in (Role.FAMILY, Role.TEACHER):
        async with await f.login(app, await f.create_user(role)) as c:
            assert (await c.get(f"{V1}/students/{kid}/report")).status_code == 404
            assert (await c.get(f"{V1}/students/{kid}/report.pdf")).status_code == 404
    async with await f.login(app, await f.create_user(Role.TEACHER)) as c:
        assert (await c.get(f"{V1}/progress/classes/{cls}")).status_code == 404
        r = await c.post(f"{V1}/progress/classes/{cls}/students/{kid}/comments", json={"body": "x"})
        assert r.status_code == 404


async def test_a_teacher_sees_only_their_own_classes_part(app):
    teacher, cls, fam, kid = await setup_class()
    other = await f.create_user(Role.TEACHER)
    second = await f.create_class(teacher=other, period=Period.TWO)
    await f.sign_up(fam, kid, second)
    for t, class_id, text in ((teacher, cls, "One"), (other, second, "Two")):
        async with await f.login(app, t) as c:
            body = {"body": text}
            r = await c.post(f"{V1}/progress/classes/{class_id}/students/{kid}/comments", json=body)
            entry = r.json()["id"]
    async with await f.login(app, teacher) as c:
        assert [x["body"] for x in (await report(c, kid))["comments"]] == ["One"]
        assert (await c.delete(f"{V1}/progress/entries/comments/{entry}")).status_code == 404
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        assert {x["body"] for x in (await report(c, kid))["comments"]} == {"One", "Two"}
        assert (await c.delete(f"{V1}/progress/entries/comments/{entry}")).status_code == 204


async def test_children_not_in_the_class_are_refused_and_removal_still_works(app):
    teacher, cls, fam, kid = await setup_class()
    _, outsider = await f.create_child()
    async with await f.login(app, teacher) as c:
        r = await c.post(f"{V1}/progress/classes/{cls}/students/{outsider}/comments", json={"body": "x"})
        assert r.status_code == 404
        await give(c, cls, kid, 5)
        await redeem(c, cls, kid, 1)
        dup = [await c.post(f"{V1}/progress/classes/{cls}/skills", json={"name": n}) for n in ("Reading", "reading")]
        assert [r.status_code for r in dup] == [201, 409]
    async with await f.login(app, fam) as c:
        assert (await c.delete(f"{V1}/me/students/{kid}")).json() == {"removed": False}
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        assert (await c.post(f"{V1}/admin/removals/{kid}", json={"approve": True})).status_code == 204
