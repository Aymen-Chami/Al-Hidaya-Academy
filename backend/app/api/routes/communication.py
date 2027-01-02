"""Messages, the weekly newsletter, the parents' assistant, and the menu badges."""

from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, status
from sqlalchemy import and_, delete, insert, select, update

from app.api.deps import CanTeachUser, CurrentUser, PrincipalUser, SessionDep, actor
from app.core import clock
from app.core.config import get_settings
from app.core.errors import not_found
from app.models import answers_t, assistant_questions_t, users_t
from app.models.enums import ADMIN_ROLES, Role
from app.schemas.communication import (
    AlertsOut,
    AnswerIn,
    AnswerOut,
    AskedOut,
    AskIn,
    AskOut,
    AssistantAdminOut,
    ClassNewsletterOut,
    CreatedOut,
    FamilyNewsletterOut,
    GuideOut,
    NewsletterCopy,
    NewsletterIn,
    OversightOut,
    RecipientOut,
    RemovedOut,
    ReplyIn,
    ThreadDetailOut,
    ThreadIn,
    ThreadOut,
)
from app.services import assistant, guide
from app.services.engine import messages as engine
from app.services.engine.newsletter import last_sunday, save_newsletter
from app.services.engine.tuition import days_before
from app.services.engine.tx import engine_tx
from app.services.queries import messages, timesheets, tuition
from app.services.queries.newsletter import family_newsletters, newsletter_status
from app.services.queries.school import removal_requests

router = APIRouter(tags=["communication"])
ASKED_SHOWN = 100

# ---------------------------------------------------------------- messages


@router.get("/messages/recipients")
async def list_recipients(user: CurrentUser, session: SessionDep) -> list[RecipientOut]:
    return [RecipientOut.model_validate(r) for r in await messages.recipients(session, user)]


@router.get("/messages")
async def list_threads(user: CurrentUser, session: SessionDep) -> list[ThreadOut]:
    return [ThreadOut.model_validate(t) for t in await messages.my_threads(session, user)]


@router.post("/messages", status_code=status.HTTP_201_CREATED)
async def start_thread(body: ThreadIn, user: CurrentUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.start_thread(tx, actor(user), **body.model_dump()))


@router.get("/messages/oversight")
async def message_oversight(user: PrincipalUser, session: SessionDep) -> OversightOut:
    """Every conversation with a teacher, and how long each teacher takes to answer."""
    return OversightOut.model_validate(await messages.oversight(session))


@router.get("/messages/{thread_id}")
async def open_thread(thread_id: int, user: CurrentUser, session: SessionDep) -> ThreadDetailOut:
    thread = await messages.open_thread(session, user, thread_id)
    if thread is None:
        raise not_found("Conversation")
    return ThreadDetailOut.model_validate(thread)


@router.post("/messages/{thread_id}/replies", status_code=status.HTTP_204_NO_CONTENT)
async def reply(thread_id: int, body: ReplyIn, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await engine.reply(tx, actor(user), thread_id, body.body)


@router.post("/messages/{thread_id}/settle", status_code=status.HTTP_204_NO_CONTENT)
async def settle(thread_id: int, user: CurrentUser) -> None:
    """The last messages need no answer, such as a "Thank you!"."""
    async with engine_tx() as tx:
        await engine.settle(tx, actor(user), thread_id)


# ---------------------------------------------------------------- newsletter


@router.get("/newsletters")
async def list_class_newsletters(
    user: CanTeachUser, session: SessionDep, sunday: date | None = None
) -> list[ClassNewsletterOut]:
    """One Sunday's newsletter for each class this person teaches (staff: every class)."""
    teacher_id = None if user.role in ADMIN_ROLES else user.id
    rows = await newsletter_status(session, sunday or last_sunday(clock.school_today()), teacher_id=teacher_id)
    return [ClassNewsletterOut.model_validate(r) for r in rows]


@router.put("/newsletters/{class_id}/{sunday}", status_code=status.HTTP_204_NO_CONTENT)
async def put_newsletter(class_id: int, sunday: date, body: NewsletterIn, user: CanTeachUser) -> None:
    async with engine_tx() as tx:
        await save_newsletter(tx, actor(user), class_id, sunday, body.covered, body.homework or None)


@router.get("/me/newsletter-copy")
async def get_newsletter_copy(user: CanTeachUser) -> NewsletterCopy:
    return NewsletterCopy(on=user.newsletter_copy)


@router.put("/me/newsletter-copy", status_code=status.HTTP_204_NO_CONTENT)
async def put_newsletter_copy(body: NewsletterCopy, user: CanTeachUser) -> None:
    async with engine_tx() as tx:
        await tx.session.execute(update(users_t).where(users_t.c.id == user.id).values(newsletter_copy=body.on))


@router.get("/me/newsletters")
async def my_newsletters(user: CurrentUser, session: SessionDep) -> list[FamilyNewsletterOut]:
    return [FamilyNewsletterOut.model_validate(n) for n in await family_newsletters(session, user.id)]


# ---------------------------------------------------------------- assistant


@router.post("/assistant/ask")
async def ask_assistant(body: AskIn, user: CurrentUser, session: SessionDep) -> AskOut:
    return AskOut.model_validate(await assistant.ask(session, user.id, user.role, body.question))


@router.get("/guide")
async def get_guide(user: CurrentUser) -> GuideOut:
    """How to do everything in the portal, for this person's role."""
    return GuideOut.model_validate(guide.guide_for(user.role))


@router.get("/assistant/answers")
async def manage_answers(user: PrincipalUser, session: SessionDep) -> AssistantAdminOut:
    """The approved answers, and the last questions people asked, with who asked."""
    answers = await session.execute(select(answers_t).order_by(answers_t.c.id))
    q, u = assistant_questions_t.c, users_t.c
    stmt = (
        select(assistant_questions_t, u.first_name, u.last_name, u.role)
        .outerjoin(users_t, and_(u.id == q.user_id, q.named))
        .order_by(q.id.desc())
        .limit(ASKED_SHOWN)
    )
    asked = [
        {**r, "by": {"name": f"{r['first_name']} {r['last_name']}", "role": r["role"]} if r["role"] else None}
        for r in (await session.execute(stmt)).mappings()
    ]
    return AssistantAdminOut(
        ai_connected=bool(get_settings().openai_api_key),
        answers=[AnswerOut.model_validate(dict(r)) for r in answers.mappings()],
        asked=[AskedOut.model_validate(r) for r in asked],
    )


@router.post("/assistant/answers", status_code=status.HTTP_201_CREATED)
async def add_answer(body: AnswerIn, user: PrincipalUser) -> CreatedOut:
    async with engine_tx() as tx:
        stmt = insert(answers_t).values(**body.model_dump(), updated_at=clock.utcnow()).returning(answers_t.c.id)
        answer_id = (await tx.session.execute(stmt)).scalar_one()
        tx.audit(actor(user), "answer.added", "answer", answer_id, question=body.question)
    return CreatedOut(id=answer_id)


@router.put("/assistant/answers/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def update_answer(answer_id: int, body: AnswerIn, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        stmt = update(answers_t).where(answers_t.c.id == answer_id)
        result = await tx.session.execute(stmt.values(**body.model_dump(), updated_at=clock.utcnow()))
        if not result.rowcount:
            raise not_found("Answer")
        tx.audit(actor(user), "answer.updated", "answer", answer_id, question=body.question)


@router.delete("/assistant/answers/{answer_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_answer(answer_id: int, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        if not (await tx.session.execute(delete(answers_t).where(answers_t.c.id == answer_id))).rowcount:
            raise not_found("Answer")
        tx.audit(actor(user), "answer.deleted", "answer", answer_id)


@router.delete("/assistant/questions/{question_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_question(question_id: int, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        stmt = delete(assistant_questions_t).where(assistant_questions_t.c.id == question_id)
        if not (await tx.session.execute(stmt)).rowcount:
            raise not_found("Question")
        tx.audit(actor(user), "question.deleted", "question", question_id)


@router.delete("/assistant/questions")
async def delete_old_questions(user: PrincipalUser, older_than_days: Annotated[int, Query(ge=0, le=365)]) -> RemovedOut:
    """Everything asked before that many days ago; 0 removes them all."""
    async with engine_tx() as tx:
        before = clock.utcnow() - timedelta(days=older_than_days)
        stmt = delete(assistant_questions_t).where(assistant_questions_t.c.created_at <= before)
        removed = (await tx.session.execute(stmt)).rowcount
        tx.audit(actor(user), "questions.deleted", "question", None, count=removed, older_than_days=older_than_days)
    return RemovedOut(removed=removed)


# ---------------------------------------------------------------- badges


@router.get("/me/alerts")
async def my_alerts(user: CurrentUser, session: SessionDep) -> AlertsOut:
    s = await tuition.settings(session)
    owed = 0
    if s:
        today = clock.school_today()
        owed = sum(
            c["balance_cents"] > 0
            and c["notice"] is None
            and c["due_date"] <= today + timedelta(days=days_before(s, c["plan"]))
            for c in await tuition.family_charges(session, user.id)
        )
    missing = 0
    if user.role == Role.TEACHER:
        rows = await newsletter_status(session, last_sunday(clock.school_today()), teacher_id=user.id)
        missing = sum(r["missing"] for r in rows)
    return AlertsOut(
        messages=await messages.unread_count(session, user),
        payments=owed,
        newsletters=missing,
        overdue=await tuition.overdue_families(session) if user.role == Role.PRINCIPAL else 0,
        payment_notices=await tuition.open_notices(session) if user.role == Role.PRINCIPAL else 0,
        timesheets=await timesheets.waiting(session) if user.role == Role.PRINCIPAL else 0,
        has_timesheet=user.role == Role.TEACHER and await timesheets.has_page(session, user.id),
        removals=len(await removal_requests(session)) if user.role == Role.PRINCIPAL else 0,
    )
