"""The Reports page, and when a child counts as needing follow-up."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import AdminUser, PrincipalUser, SessionDep, actor
from app.core import clock
from app.models import follow_up_settings_t
from app.models.enums import Role
from app.schemas.community import AnalyticsOut, FollowUpSettings, ReportCardsOut, ReportsOut
from app.services.analytics_pdf import render_analytics_pdf
from app.services.engine.tx import engine_tx
from app.services.queries import analytics, reports

router = APIRouter(tags=["reports"])


@router.get("/admin/reports")
async def get_reports(user: AdminUser, session: SessionDep) -> ReportsOut:
    """Seats, late arrivals and enrollment; how teachers keep up is for the Principal only."""
    return ReportsOut.model_validate(
        {
            "seats": await reports.seats(session),
            "late": await reports.late_arrivals(session),
            "enrollment": await reports.enrollment_by_month(session),
            "teachers": await reports.teacher_work(session) if user.role == Role.PRINCIPAL else None,
        }
    )


async def _analytics(user: AdminUser, session: SessionDep, quarter: Annotated[int | None, Query(ge=1, le=4)] = None):
    """Money and feedback are for the Principal only. `quarter` is for the report cards."""
    principal = user.role == Role.PRINCIPAL
    return {
        "report_cards": await analytics.report_cards(session, quarter),
        "learning": await analytics.learning(session),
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
