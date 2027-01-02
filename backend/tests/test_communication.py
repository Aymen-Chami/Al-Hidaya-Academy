"""Messages, the newsletter reminder, and the assistant."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.core.config import get_settings
from app.models.enums import Role
from app.services import assistant
from app.services.notify.scheduled import run_scheduled
from tests import factories as f

V1 = "/api/v1"


async def taught_family():
    teacher = await f.create_user(Role.TEACHER)
    cls = await f.create_class(teacher=teacher)
    fam, kid = await f.create_child()
    await f.sign_up(fam, kid, cls)
    return teacher, cls, fam, kid


async def start(c, teacher=None, body="How is he doing?"):
    json = {"kind": "teacher" if teacher else "school", "subject": "Hello", "body": body}
    return await c.post(f"{V1}/messages", json=json | ({"teacher_id": teacher.id} if teacher else {}))


async def unread(c):
    return (await c.get(f"{V1}/me/alerts")).json()["messages"]


async def test_parent_and_teacher_talk_and_the_principal_tracks_the_response(app, frozen_clock):
    teacher, _, fam, _ = await taught_family()
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, fam) as p, await f.login(app, teacher) as t, await f.login(app, principal) as boss:
        assert [r["id"] for r in (await p.get(f"{V1}/messages/recipients")).json()] == [teacher.id]
        thread = (await start(p, teacher)).json()["id"]
        assert [m["to_email"] for m in await f.outbox("new_message")] == [teacher.email]
        assert (await unread(t), await unread(p), await unread(boss)) == (1, 0, 0)

        frozen_clock.advance(hours=2)
        await p.post(f"{V1}/messages/{thread}/replies", json={"body": "Also, any homework?"})
        frozen_clock.advance(hours=4)
        waiting = (await boss.get(f"{V1}/messages/oversight")).json()["teachers"][0]
        assert (waiting["waiting"], waiting["longest_wait_hours"], waiting["typical_hours"]) == (1, 6.0, None)

        assert (await t.get(f"{V1}/messages/{thread}")).json()["can_reply"]
        assert await unread(t) == 0
        await t.post(f"{V1}/messages/{thread}/replies", json={"body": "Very well!"})
        done = (await boss.get(f"{V1}/messages/oversight")).json()["teachers"][0]
        assert (done["waiting"], done["typical_hours"]) == (0, 6.0)
        assert await unread(p) == 1

        # The Principal reads it without joining in.
        seen = (await boss.get(f"{V1}/messages/{thread}")).json()
        assert len(seen["messages"]) == 3 and not seen["can_reply"]
        assert (await boss.post(f"{V1}/messages/{thread}/replies", json={"body": "x"})).status_code == 404


async def test_messages_are_private_and_limited_to_your_childrens_teachers(app):
    teacher, _, fam, _ = await taught_family()
    async with await f.login(app, fam) as c:
        thread = (await start(c, teacher)).json()["id"]
    for role in (Role.FAMILY, Role.TEACHER, Role.MANAGEMENT):
        async with await f.login(app, await f.create_user(role)) as c:
            assert (await c.get(f"{V1}/messages/{thread}")).status_code == 404
            assert (await c.get(f"{V1}/messages")).json() == []
    async with await f.login(app, await f.create_user()) as c:
        assert (await start(c, teacher)).json()["error"]["code"] == "NOT_YOUR_TEACHER"


async def test_school_questions_reach_the_principal_who_can_answer(app):
    principal, fam = await f.create_user(Role.PRINCIPAL), await f.create_user()
    async with await f.login(app, fam) as p, await f.login(app, principal) as boss:
        thread = (await start(p, body="When does school start?")).json()["id"]
        assert [m["to_email"] for m in await f.outbox("new_message")] == [principal.email]
        assert await unread(boss) == 1
        r = await boss.post(f"{V1}/messages/{thread}/replies", json={"body": "At 10."})
        assert r.status_code == 204
        assert [m["body"] for m in (await p.get(f"{V1}/messages/{thread}")).json()["messages"]][1] == "At 10."


SUNDAY = "2026-10-04"


@pytest.fixture
def at(frozen_clock):
    def move(day, hour=17):  # 17:00 UTC is 10:00 at the school in October
        frozen_clock.now = datetime(2026, 10, day, hour, tzinfo=UTC)

    move(4)
    return move


async def mark(app, teacher, cls, kid, status="on_time"):
    async with await f.login(app, teacher) as c:
        body = {"marks": [{"student_id": kid, "status": status}]}
        assert (await c.put(f"{V1}/attendance/classes/{cls}/days/{SUNDAY}", json=body)).status_code == 204


async def test_a_thank_you_can_be_set_aside_by_the_teacher_only(app, frozen_clock):
    teacher, _, fam, _ = await taught_family()
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, fam) as p, await f.login(app, teacher) as t, await f.login(app, principal) as boss:

        async def watched():
            return (await boss.get(f"{V1}/messages/oversight")).json()["teachers"][0]

        thread = (await start(p, teacher, "Thank you!")).json()["id"]
        url = f"{V1}/messages/{thread}"
        assert (await t.get(url)).json()["can_settle"] and not (await p.get(url)).json()["can_settle"]
        assert not (await boss.get(url)).json()["can_settle"]
        for other in (p, boss):
            assert (await other.post(f"{url}/settle")).status_code == 404
        assert (await t.post(f"{url}/settle")).status_code == 204
        assert (await watched())["waiting"] == 0 and not (await t.get(url)).json()["can_settle"]
        frozen_clock.advance(hours=90)
        await p.post(f"{url}/replies", json={"body": "One more thing?"})
        assert (await watched())["waiting"] == 1  # a new question waits again
        frozen_clock.advance(hours=3)
        await t.post(f"{url}/replies", json={"body": "Sure"})
        assert (await watched())["typical_hours"] == 3.0


async def test_newsletter_reminder_goes_once_on_monday_to_those_who_owe_one(app, at):
    teacher, cls, fam, kid = await taught_family()
    done, done_cls, _, done_kid = await taught_family()
    await mark(app, teacher, cls, kid)
    await mark(app, done, done_cls, done_kid)
    async with await f.login(app, done) as c:
        r = await c.put(f"{V1}/newsletters/{done_cls}/{SUNDAY}", json={"covered": "Surah Al-Fil"})
        assert r.status_code == 204

    sent = []
    for day, hour in ((4, 20), (5, 15), (5, 17), (5, 20), (6, 15), (6, 17)):
        at(day, hour)
        await run_scheduled()
        sent.append(len(await f.outbox("newsletter_reminder")))
    assert sent == [0, 0, 1, 1, 1, 1]
    assert (await f.outbox("newsletter_reminder"))[0]["to_email"] == teacher.email
    async with await f.login(app, teacher) as c:
        assert (await c.get(f"{V1}/me/alerts")).json()["newsletters"] == 1
        await c.put(f"{V1}/newsletters/{cls}/{SUNDAY}", json={"covered": "Arabic letters", "homework": "Page 4"})
        assert (await c.get(f"{V1}/me/alerts")).json()["newsletters"] == 0
        assert (await c.put(f"{V1}/newsletters/{done_cls}/{SUNDAY}", json={"covered": "x"})).status_code == 404
        r = await c.put(f"{V1}/newsletters/{cls}/2026-10-05", json={"covered": "x"})
        assert r.json()["error"]["code"] == "INVALID_WEEK"
    async with await f.login(app, fam) as c:
        assert [n["covered"] for n in (await c.get(f"{V1}/me/newsletters")).json()] == ["Arabic letters"]
        at(6, 15)  # parents see it from Tuesday at 9 am, with the email
        assert (await c.get(f"{V1}/me/newsletters")).json() == (await c.get(f"{V1}/me/homework")).json() == []


async def test_no_newsletter_reminder_when_school_was_closed(app, at):
    teacher, cls, _, kid = await taught_family()
    at(5)
    await run_scheduled()  # nobody took attendance
    at(4)
    await mark(app, teacher, cls, kid, "other")
    at(5)
    await run_scheduled()
    assert await f.outbox("newsletter_reminder") == []


async def add_answer(app, question, answer, **more):
    async with await f.login(app, await f.create_user(Role.PRINCIPAL)) as c:
        body = {"question": question, "answer": answer, **more}
        assert (await c.post(f"{V1}/assistant/answers", json=body)).status_code == 201


async def ask(app, question, user=None):
    async with await f.login(app, user or await f.create_user()) as c:
        got = (await c.post(f"{V1}/assistant/ask", json={"question": question})).json()
        return {k: v for k, v in got.items() if k not in ("topic", "more")}  # see test_guide.py


async def test_assistant_without_ai_uses_only_published_answers(app):
    await add_answer(app, "What are the school hours?", "Sundays, 10 to 1.")
    await add_answer(app, "How much is parking?", "Secret draft.", published=False)
    assert await ask(app, "hours?") == {"answer": "Sundays, 10 to 1.", "answered": True, "used_ai": False}
    for question in ("How much is parking?", "Can my kid bring a horse?"):
        assert (await ask(app, question))["answered"] is False


@pytest.fixture
def openai(monkeypatch):
    """Pretends to be OpenAI; `reply` is (status code, model's text)."""
    calls, reply = [], {"now": (200, '{"answered": true, "answer": "We open at 10."}')}

    def handler(request):
        calls.append(request)
        code, text = reply["now"]
        item = {"type": "message", "content": [{"type": "output_text", "text": text}]}
        return httpx.Response(code, json={"output": [{"type": "reasoning"}, item]})

    real = httpx.AsyncClient
    monkeypatch.setattr(assistant.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(get_settings(), "openai_api_key", "test-key")
    return calls, reply


async def test_assistant_gives_the_model_school_facts_but_no_personal_data(app, openai):
    calls, _ = openai
    _, _, fam, _ = await taught_family()
    await add_answer(app, "What are the school hours?", "Sundays, 10 to 1.")
    got = await ask(app, "When do you open?", fam)
    assert got == {"answer": "We open at 10.", "answered": True, "used_ai": True}
    sent = calls[0].content.decode()
    assert "Sundays, 10 to 1." in sent and "seats left" in sent and '"store":false' in sent
    assert fam.email not in sent and fam.first_name not in sent and "Kid" not in sent


@pytest.mark.parametrize("bad", [(500, "{}"), (200, "not json"), (200, "[]")])
async def test_assistant_falls_back_when_the_model_fails(app, openai, bad):
    openai[1]["now"] = bad
    await add_answer(app, "What are the school hours?", "Sundays, 10 to 1.")
    assert await ask(app, "School hours?") == {"answer": "Sundays, 10 to 1.", "answered": True, "used_ai": False}


async def test_assistant_has_a_daily_limit(app, monkeypatch, frozen_clock):
    monkeypatch.setattr(get_settings(), "assistant_daily_limit", 2)
    fam = await f.create_user()
    results = [await ask(app, "hours?", fam) for _ in range(3)]
    assert results[2]["error"]["code"] == "TOO_MANY_QUESTIONS"
    frozen_clock.now += timedelta(days=1, minutes=1)
    assert "answer" in await ask(app, "hours?", fam)


async def test_a_correction_by_the_principal_keeps_the_teachers_name(app):
    teacher, cls, fam, _ = await taught_family()
    principal = await f.create_user(Role.PRINCIPAL)
    for who, text in ((teacher, "Surah Al-Fatihah"), (principal, "Surah Al-Fatiha")):
        async with await f.login(app, who) as c:
            assert (await c.put(f"{V1}/newsletters/{cls}/2026-09-06", json={"covered": text})).status_code == 204
    async with await f.login(app, fam) as c:
        [letter] = (await c.get(f"{V1}/me/newsletters")).json()
    assert letter["covered"] == "Surah Al-Fatiha" and teacher.first_name in letter["teacher"]


async def test_people_can_be_found_by_a_childs_name_with_classes_and_teachers(app):
    teacher, cls, fam, kid = await taught_family()
    principal = await f.create_user(Role.PRINCIPAL)
    async with await f.login(app, principal) as c:
        [child] = (await c.get(f"{V1}/admin/students", params={"family_id": fam.id})).json()
        [person] = (await c.get(f"{V1}/admin/users", params={"q": child["first_name"].upper()})).json()
        staff = (await c.get(f"{V1}/admin/users", params={"role": "teacher"})).json()
        everyone = (await c.get(f"{V1}/attendance/students")).json()
    assert person["id"] == fam.id and [k["id"] for k in person["children"]] == [kid]
    assert teacher.first_name in person["children"][0]["classes"][0]["teacher"]
    assert len(staff[0]["teaches"]) == 1
    assert [(s["student_id"], s["class_ids"]) for s in everyone] == [(kid, [cls])]
    async with await f.login(app, await f.create_user(Role.TEACHER)) as c:
        assert (await c.get(f"{V1}/attendance/students")).json() == []
