from email import message_from_bytes

from app.core.config import get_settings
from app.core.errors import DomainError
from app.models.enums import Period, Role
from app.services.engine import enrollments
from app.services.engine.tx import engine_tx
from app.services.notify.backends import build_message
from app.services.notify.rich_text import to_html, to_plain
from app.services.notify.templates import TEMPLATES, render, render_email
from app.services.notify.worker import OutboxWorker
from tests import factories as f


async def test_no_email_is_queued_when_the_change_is_refused(app):
    principal = await f.create_user(Role.PRINCIPAL)
    fam, kid = await f.create_child()
    cls = await f.create_class()
    eid = await f.sign_up(fam, kid, cls)
    try:
        async with engine_tx() as tx:
            await enrollments.approve(tx, f.actor(principal), eid)
            raise DomainError("BOOM", "simulated failure after queuing an email")
    except DomainError:
        pass
    assert await f.outbox() == [], "the email row must roll back with the change"


async def test_worker_sends_and_scrubs_codes(client, mail):
    await client.post("/api/v1/auth/signup/request-code", json={"email": "new@example.com"})
    (row,) = await f.outbox("signup_code")
    code = row["params"]["code"]
    assert await OutboxWorker(mail).run_once() == 1
    (sent,) = mail.sent
    assert sent.to == "new@example.com"
    assert code in sent.subject and code in sent.body
    (row,) = await f.outbox("signup_code")
    assert row["sent_at"] is not None
    assert "code" not in row["params"], "codes aren't kept after delivery"
    assert await OutboxWorker(mail).run_once() == 0


async def test_worker_retries_with_backoff_then_gives_up(mail, frozen_clock):
    fam, kid = await f.create_child()
    principal = await f.create_user(Role.PRINCIPAL)
    eid = await f.sign_up(fam, kid, await f.create_class())
    async with engine_tx() as tx:
        await enrollments.approve(tx, f.actor(principal), eid)

    mail.fail_next = 1
    worker = OutboxWorker(mail)
    assert await worker.run_once() == 1
    (row,) = await f.outbox()
    assert row["sent_at"] is None and row["attempts"] == 1 and row["last_error"]
    assert await worker.run_once() == 0, "not due again until the backoff passes"
    frozen_clock.advance(minutes=2)
    assert await worker.run_once() == 1
    (row,) = await f.outbox()
    assert row["sent_at"] is not None
    assert [e.to for e in mail.sent] == [fam.email]

    # A permanently failing email stops being retried after the max attempts.
    eid2 = await f.sign_up(fam, kid, await f.create_class(period=Period.TWO))
    async with engine_tx() as tx:
        await enrollments.reject(tx, f.actor(principal), eid2, None)
    mail.fail_next = 1000
    for _ in range(get_settings().outbox_max_attempts + 3):
        await worker.run_once()
        frozen_clock.advance(hours=2)
    (failing,) = await f.outbox("enrollment_rejected")
    assert failing["sent_at"] is None
    assert failing["attempts"] == get_settings().outbox_max_attempts


def test_every_template_renders():
    samples = {
        "days": 7,
        "code": "123456",
        "ttl_minutes": 15,
        "first_name": "Aisha",
        "role": "teacher",
        "student_name": "Zaid Ahmed",
        "class_name": "Seerah",
        "period_label": "Period 2",
        "reason": "Not registered",
        "from_class_name": "Arabic",
        "status": "approved",
        "pruned": ["Fiqh"],
        "waitlisted": True,
        "charges": [{"label": "October 2026", "amount": "$50.00", "due_date": "October 5, 2026"}],
        "label": "October 2026",
        "month": "October 2026",
        "what": "entered",
        "items": ["Snacks: fruit salad"],
        "amount": "$50.00",
        "total": "$50.00",
        "due_now": False,
        "day": "Sunday, October 4",
        "title": "Snow day",
        "approved": False,
        "children": [{"student": "Zaid Ahmed", "classes": ["Seerah"]}],
        "instructions": "Zelle",
        "sender": "Fatima Ahmed",
        "subject": "Hello",
        "body": "Salaam",
        "sunday": "October 4",
        "classes": ["Seerah"],
        "hours": True,
        "left": ["Seerah: take attendance"],
        "visited": True,
        "old_class": "Arabic",
        "teacher": "Aisha K.",
        "value": "Give Grace",
        "stars": [{"child": "Zaid", "stars": 1}],
    }
    digest = [{"name": "Seerah", "covered": "Badr", "homework": None, "teacher": "Aisha K."}]
    digest[0] |= {"period": "Period 2", "children": ["Zaid"]}
    for name in TEMPLATES:
        subject, body = render(name, samples | ({"classes": digest} if name.endswith("_newsletter") else {}))
        assert subject and body and "Al Hidayah" in body
        params = samples | ({"classes": digest} if name.endswith("_newsletter") else {})
        same_subject, same_body, html = render_email(name, params)
        assert (same_subject, same_body) == (subject, body) and "cid:" in html
        assert ("/#/" in html) != name.endswith("_code")  # a button, except where a code has to be typed


MESSAGE = """Assalamu alaikum,

## What to bring
- A **water** bottle
- See https://example.org/list.

1. Park
2. Walk
[Register here](https://example.org/a?b=1&c=2) <script>alert(1)</script>
Snack: 2 * 3 ** odd"""


def test_formatting_becomes_html_and_nothing_else_can():
    html = to_html(MESSAGE, formatted=True)
    for part in (
        "What to bring</h2>",
        "A <strong>water</strong> bottle</li>",
        '<a href="https://example.org/list"',
        "</a>.</li>",
        '<a href="https://example.org/a?b=1&amp;c=2"',
        ">Register here</a>",
        "&lt;script&gt;alert(1)&lt;/script&gt;",
        "2 * 3 ** odd",
    ):
        assert part in html, part
    assert html.count("<li") == 4 and "<script" not in html
    assert "href" not in to_html("[x](javascript:alert(1))", formatted=True)
    assert '"onmouseover' not in to_html('https://x.org/"onmouseover=alert(1)', formatted=True)


def test_the_plain_version_has_the_words_without_the_marks():
    plain = to_plain(MESSAGE)
    assert "What to bring\n- A water bottle" in plain and "##" not in plain
    assert "Register here (https://example.org/a?b=1&c=2)" in plain


def test_text_from_parents_is_not_formatted():
    html = to_html("**hi** [bank](https://evil.example)\n## x")
    assert "<strong>" not in html and ">bank</a>" not in html and "<h2" not in html


def test_the_message_has_both_versions_and_the_logo():
    subject, body, html = render_email("announcement", {"title": "Eid <party>", "body": "**Join** us"})
    msg = build_message("School <a@example.com>", "b@example.com", subject, body, html)
    plain, related = msg.iter_parts()
    page, image = related.iter_parts()
    assert plain.get_content().startswith("Join us") and "<strong>Join</strong>" in page.get_content()
    assert "Eid &lt;party&gt;" in page.get_content()
    assert image["Content-ID"] == "<logo@alhidayah>" and image.get_content()[:4] == b"\x89PNG"
    assert message_from_bytes(msg.as_bytes()).is_multipart()


async def test_a_test_announcement_goes_only_to_the_writer(app):
    principal = await f.create_user(Role.PRINCIPAL)
    await f.create_family()
    async with await f.login(app, principal) as c:
        assert (await c.post("/api/v1/announcements/test", json={"title": "Hi", "body": "x"})).status_code == 204
        assert (await c.get("/api/v1/announcements")).json() == []
    assert [m["to_email"] for m in await f.outbox("announcement")] == [principal.email]
