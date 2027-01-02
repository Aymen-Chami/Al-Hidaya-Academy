"""The Reports page, and when a child counts as needing follow-up."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import AdminUser, CanTeachUser, CurrentUser, PrincipalUser, SessionDep, actor
from app.core import clock
from app.models import checklist_items_t, follow_up_settings_t
from app.models.enums import Role
from app.schemas.communication import CreatedOut
from app.schemas.community import (
    AnalyticsOut,
    ChecklistItemIn,
    ChecklistItemOut,
    FollowUpDoneIn,
    FollowUpSettings,
    MyChecklistOut,
    PortalSettingsIn,
    PortalUseOut,
    ReportCardsOut,
    ReportsOut,
    TeacherWorkOut,
    TickIn,
)
from app.services.analytics_pdf import render_analytics_pdf
from app.services.engine import checklist, miss_you
from app.services.engine.tx import engine_tx
from app.services.queries import analytics, reports, teaching, visits
from app.services.queries.progress import sunday_of

router = APIRouter(tags=["reports"])


@router.get("/admin/reports")
async def get_reports(user: AdminUser, session: SessionDep) -> ReportsOut:
    """Seats, late arrivals and enrollment; how teachers keep up is for the Principal only."""
    return ReportsOut.model_validate(
        {
            "seats": await reports.seats(session),
            "late": await reports.late_arrivals(session),
            "enrollment": await reports.enrollment_by_month(session),
            "teachers": await teaching.teacher_work(session) if user.role == Role.PRINCIPAL else None,
        }
    )


async def _analytics(user: AdminUser, session: SessionDep, quarter: Annotated[int | None, Query(ge=1, le=4)] = None):
    """Money and feedback are for the Principal only. `quarter` is for the report cards."""
    principal = user.role == Role.PRINCIPAL
    return {
        "report_cards": await analytics.report_cards(session, quarter),
        "learning": await analytics.learning(session),
        "homework": await analytics.homework(session),
        "attendance": await analytics.attendance(session),
        "tuition": await analytics.tuition_ahead(session) if principal else None,
        "families": await analytics.families(session, with_feedback=principal),
    }


Analytics = Annotated[dict, Depends(_analytics)]


@router.get("/admin/analytics")
async def get_analytics(data: Analytics) -> AnalyticsOut:
    """Report cards, learning, attendance by class, tuition ahead, and how families are set up."""
    return AnalyticsOut.model_validate(data)


@router.get("/admin/report-cards")
async def get_report_cards(
    _: AdminUser, session: SessionDep, quarter: Annotated[int, Query(ge=1, le=4)]
) -> ReportCardsOut:
    return ReportCardsOut.model_validate(await analytics.report_cards(session, quarter))


@router.get("/admin/reports.pdf")
async def get_reports_pdf(data: Analytics, session: SessionDep) -> Response:
    """The same numbers to print or take to a meeting, without the names."""
    data["seats"] = await reports.seats(session)
    data["enrollment"] = await reports.enrollment_by_month(session)
    await session.commit()
    pdf = await asyncio.to_thread(render_analytics_pdf, data, clock.school_today())
    name = f"school-report-{clock.school_today()}.pdf"
    headers = {"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"}
    return Response(pdf, media_type="application/pdf", headers=headers)


@router.get("/admin/follow-up-settings")
async def get_follow_up_settings(user: AdminUser, session: SessionDep) -> FollowUpSettings:
    return FollowUpSettings.model_validate(await reports.follow_up_settings(session))


@router.put("/admin/follow-up-settings", status_code=status.HTTP_204_NO_CONTENT)
async def save_follow_up_settings(body: FollowUpSettings, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        values = body.model_dump()
        stmt = pg_insert(follow_up_settings_t).values(id=1, **values)
        await tx.session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=values))
        tx.audit(actor(user), "follow_up.settings_saved", "follow_up", None, **values)


@router.put("/admin/follow-ups/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def finish_follow_up(student_id: int, body: FollowUpDoneIn, user: AdminUser) -> None:
    """Takes the child off the follow-up list until they're absent again."""
    async with engine_tx() as tx:
        await checklist.finish_follow_up(tx, actor(user), student_id, body.note or None)


@router.delete("/admin/follow-ups/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def reopen_follow_up(student_id: int, user: AdminUser) -> None:
    async with engine_tx() as tx:
        await checklist.reopen_follow_up(tx, actor(user), student_id)


@router.get("/me/checklist")
async def my_checklist(user: CanTeachUser, session: SessionDep) -> MyChecklistOut:
    """What's done and what's left for the latest Sunday, for the classes this person teaches."""
    day = sunday_of(clock.school_today())
    return MyChecklistOut.model_validate(await teaching.my_checklist(session, user.id, day))


@router.get("/me/rating")
async def my_rating(user: CanTeachUser, session: SessionDep) -> TeacherWorkOut | None:
    """The same rating the Principal sees, for this person alone. None while they have no class."""
    mine = next((t for t in await teaching.teacher_work(session) if t["id"] == user.id), None)
    return TeacherWorkOut.model_validate(mine) if mine else None


@router.put("/me/checklist/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def tick_checklist(item_id: int, body: TickIn, user: CanTeachUser) -> None:
    async with engine_tx() as tx:
        await checklist.tick(tx, actor(user), item_id, body.day, body.done)


@router.get("/admin/checklist-items")
async def list_checklist_items(_: PrincipalUser, session: SessionDep) -> list[ChecklistItemOut]:
    rows = await session.execute(select(checklist_items_t).order_by(checklist_items_t.c.id))
    return [ChecklistItemOut.model_validate(r) for r in rows.mappings()]


@router.post("/admin/checklist-items", status_code=status.HTTP_201_CREATED)
async def add_checklist_item(body: ChecklistItemIn, user: PrincipalUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await checklist.add_item(tx, actor(user), body.name))


@router.delete("/admin/checklist-items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_checklist_item(item_id: int, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await checklist.remove_item(tx, actor(user), item_id)


@router.post("/me/visit", status_code=status.HTTP_204_NO_CONTENT)
async def record_visit(user: CurrentUser, session: SessionDep) -> None:
    await visits.record_visit(session, user.id)
    await session.commit()


@router.get("/admin/portal-use")
async def get_portal_use(_: PrincipalUser, session: SessionDep) -> PortalUseOut:
    return PortalUseOut.model_validate(await visits.portal_use(session))


@router.put("/admin/portal-use", status_code=status.HTTP_204_NO_CONTENT)
async def save_portal_settings(body: PortalSettingsIn, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await miss_you.save_settings(tx, actor(user), body.miss_you_days)
