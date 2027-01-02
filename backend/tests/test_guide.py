"""The guide: who sees what, and that everyday questions find the right topic."""

import pytest
from sqlalchemy import update

from app.db.session import get_db
from app.models import assistant_questions_t
from app.models.enums import Role
from app.services import guide
from tests import factories as f

V1 = "/api/v1"
F, T, M, P = Role.FAMILY, Role.TEACHER, Role.MANAGEMENT, Role.PRINCIPAL


@pytest.mark.parametrize(
    ("role", "question", "topic"),
    [
        (F, "how do i report an absence", "absence"),
        (F, "my son is sick tomorrow what should I do", "absence"),
        (F, "How can I pay?", "pay"),
        (F, "i already paid with zelle", "tell-paid"),
        (F, "where is my receipt", "receipt"),
        (F, "how do I talk to the teacher", "message-teacher"),
        (F, "I forgot my password", "log-in"),
        (F, "how do I print the report card", "report-card-parent"),
        (F, "where do I tick the homework", "homework-parent"),
        (F, "add allergies", "safety"),
        (F, "how do I give a home star", "home-stars"),
        (F, "is there school next week, holidays", "calendar-parent"),
        (F, "register my daughter for a class", "sign-up-class"),
        (F, "How do I register my child?", "register"),
        (T, "how do I take attendance", "attendance"),
        (T, "I made a mistake in attendance last Sunday", "attendance-fix"),
        (T, "how to give stars", "stars"),
        (T, "where do I record my hours", "hours"),
        (T, "when is the newsletter due", "newsletter-write"),
        (T, "how do I reply to a parent", "reply-parent"),
        (T, "what do I have to do on sunday", "sunday-teacher"),
        (T, "how is my rating calculated", "rating-teacher"),
        (T, "how do I write a comment about a student", "progress-level"),
        (T, "who did the homework", "homework-ticks"),
        (T, "report an absence for my child", "absence"),
        (P, "how do I move a student to another class", "move-student"),
        (P, "how do I record a payment", "record-payment"),
        (P, "who hasn't paid", "unpaid"),
        (P, "approve a new student", "approve"),
        (P, "how do I send an announcement", "announce"),
        (P, "where is the value of the week", "value-week"),
        (P, "who uses the portal", "portal-use"),
        (P, "add a new teacher", "add-teacher"),
        (P, "change the tuition fee", "fees"),
        (P, "start a new school year", "new-year"),
        (P, "switch a child from quarterly to monthly", "plan"),
        (P, "add a holiday", "calendar-add"),
        (M, "print all report cards", "report-cards"),
    ],
)
def test_everyday_questions_find_their_topic(role, question, topic):
    assert guide.find(question, role)[0][1]["id"] == topic


@pytest.mark.parametrize("question", ["What is the meaning of life?", "hello", "how do I", "recipe for bread"])
def test_other_questions_find_nothing(question):
    assert guide.find(question, F) == []


def test_every_topic_is_complete_and_kept_to_its_role():
    topics = guide._guide()["topics"]
    assert len({t["id"] for t in topics}) == len(topics)
    assert all(t["steps"] and t["title"] and set(t["roles"]) <= set(Role) for t in topics)
    staff_only = {t["id"] for t in topics if not {F, T} & set(t["roles"])}
    assert not staff_only & {t["id"] for role in (F, T) for t in guide.topics_for(role)}
    assert "record-payment" not in {t["id"] for t in guide.topics_for(M)}


async def test_the_guide_page_and_the_chat(app):
    roles = {F: [F], T: [T, F], M: [M, F], P: [P, M, T, F]}
    for role, seen in roles.items():
        async with await f.login(app, await f.create_user(role)) as c:
            got = (await c.get(f"{V1}/guide")).json()["guides"]
            assert [g["role"] for g in got] == seen and all(g["start"] and g["topics"] for g in got)
    async with await f.login(app, await f.create_user(P)) as c:
        ask = {"question": "How do I record a payment?"}
        got = (await c.post(f"{V1}/assistant/ask", json=ask)).json()
        assert got["topic"]["page"] == "payments" and got["answer"].startswith("Record a payment\n1. ")
        assert got["answered"] and len(got["more"]) <= 3
        body = {"question": "How do I record a payment?", "answer": "Ask me first."}
        assert (await c.post(f"{V1}/assistant/answers", json=body)).status_code == 201
        got = (await c.post(f"{V1}/assistant/ask", json=ask)).json()
        assert got["answer"] == "Ask me first." and got["topic"] is None  # the school's own words win
        assert got["more"][0]["id"] == "record-payment"


async def test_the_principal_sees_who_asked_from_now_on(app):
    parent = await f.create_user(F)
    async with await f.login(app, parent) as c:
        for question in ("Is there parking?", "Can we bring a horse?"):
            await c.post(f"{V1}/assistant/ask", json={"question": question})
    async with get_db().sessionmaker() as session, session.begin():  # as if asked before people were told
        q = assistant_questions_t
        await session.execute(update(q).where(q.c.question == "Is there parking?").values(named=False))
    async with await f.login(app, await f.create_user(P)) as c:
        new, old = (await c.get(f"{V1}/assistant/answers")).json()["asked"]
    assert new["by"] == {"name": f"{parent.first_name} {parent.last_name}", "role": "family"} and old["by"] is None
    async with await f.login(app, await f.create_user(M)) as c:
        assert (await c.get(f"{V1}/assistant/answers")).status_code == 403


async def test_the_principal_can_remove_one_question_or_the_old_ones(app, frozen_clock):
    async with await f.login(app, await f.create_user(F)) as c:
        for question in ("Old one?", "Recent one?", "Last one?"):
            await c.post(f"{V1}/assistant/ask", json={"question": question})
            frozen_clock.advance(hours=24 * 5)
    async with await f.login(app, await f.create_user(P)) as c:

        async def left():
            return [q["question"] for q in (await c.get(f"{V1}/assistant/answers")).json()["asked"]]

        url = f"{V1}/assistant/questions"
        assert (await c.delete(url)).status_code == 422  # never everything by accident
        assert (await c.delete(url, params={"older_than_days": 12})).json() == {"removed": 1}
        assert await left() == ["Last one?", "Recent one?"]
        newest = (await c.get(f"{V1}/assistant/answers")).json()["asked"][0]["id"]
        assert (await c.delete(f"{url}/{newest}")).status_code == 204
        assert (await c.delete(f"{url}/{newest}")).status_code == 404
        assert (await c.delete(url, params={"older_than_days": 0})).json() == {"removed": 1}
        assert await left() == []
