"""The Reports page, and when a child counts as needing follow-up."""

from fastapi import APIRouter, status
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import AdminUser, PrincipalUser, SessionDep, actor
from app.models import follow_up_settings_t
from app.models.enums import Role
from app.schemas.community import FollowUpSettings, ReportsOut
from app.services.engine.tx import engine_tx
from app.services.queries import reports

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
