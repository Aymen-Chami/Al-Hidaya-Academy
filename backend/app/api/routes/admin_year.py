"""Starting a new school year (Principal only): enrollment PDFs and the yearly reset."""

from fastapi import APIRouter, Response, status

from app.api.deps import PrincipalUser, SessionDep, actor
from app.core import clock
from app.core.errors import not_found
from app.schemas.attendance import YearArchiveOut, YearResetIn
from app.services.engine.tx import engine_tx
from app.services.engine.year import reset_year
from app.services.queries import report
from app.services.report_pdf import render_enrollment_pdf, report_filename

router = APIRouter(prefix="/admin", tags=["admin: school year"])


def _pdf(content: bytes, filename: str) -> Response:
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/enrollment.pdf")
async def current_enrollment_pdf(user: PrincipalUser, session: SessionDep) -> Response:
    """The enrollment as it stands now. Changes nothing."""
    now = clock.utcnow()
    return _pdf(render_enrollment_pdf(await report.enrollment_report(session), now), report_filename(now))


@router.post("/year-reset", status_code=status.HTTP_201_CREATED)
async def start_new_year(body: YearResetIn, user: PrincipalUser, session: SessionDep) -> YearArchiveOut:
    """Saves the enrollment PDF, then clears enrollments, waitlists and attendance (all or nothing)."""
    async with engine_tx() as tx:
        archive_id = await reset_year(tx, actor(user))
    archive = await report.get_archive(session, archive_id)
    return YearArchiveOut.model_validate(archive)


@router.get("/archives")
async def list_year_archives(user: PrincipalUser, session: SessionDep) -> list[YearArchiveOut]:
    return [YearArchiveOut.model_validate(a) for a in await report.list_archives(session)]


@router.get("/archives/{archive_id}/pdf")
async def download_year_archive(archive_id: int, user: PrincipalUser, session: SessionDep) -> Response:
    archive = await report.get_archive(session, archive_id)
    if archive is None:
        raise not_found("Archive")
    return _pdf(archive["pdf"], archive["filename"])
