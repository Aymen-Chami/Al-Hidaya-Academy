"""Starting a new school year (Principal only): enrollment files and the yearly reset."""

import asyncio

from fastapi import APIRouter, Response, status

from app.api.deps import PrincipalUser, SessionDep, actor
from app.core import clock
from app.core.errors import not_found
from app.schemas.attendance import YearArchiveOut, YearResetIn
from app.services.engine.tx import engine_tx
from app.services.engine.year import reset_year
from app.services.queries import report
from app.services.report_pdf import render_enrollment_pdf, report_filename
from app.services.students_xlsx import render_students_xlsx, students_filename

router = APIRouter(prefix="/admin", tags=["admin: school year"])


PDF = "application/pdf"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(content: bytes, filename: str, media_type: str) -> Response:
    return Response(
        content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/enrollment.pdf")
async def current_enrollment_pdf(user: PrincipalUser, session: SessionDep) -> Response:
    """The enrollment as it stands now. Changes nothing."""
    now = clock.utcnow()
    data = await report.enrollment_report(session)
    await session.commit()  # done reading: don't hold the connection while drawing
    return _file(await asyncio.to_thread(render_enrollment_pdf, data, now), report_filename(now), PDF)


@router.get("/students.xlsx")
async def current_students_excel(user: PrincipalUser, session: SessionDep, blank: bool = False) -> Response:
    """The student list and day-by-day attendance as they stand now, or an empty list to fill in."""
    if blank:
        return _file(render_students_xlsx(None, []), "al-hidayah-students-blank.xlsx", XLSX)
    data, marks = await report.enrollment_report(session), await report.all_marks(session)
    await session.commit()
    content = await asyncio.to_thread(render_students_xlsx, data, marks)
    return _file(content, students_filename(clock.utcnow()), XLSX)


@router.post("/year-reset", status_code=status.HTTP_201_CREATED)
async def start_new_year(body: YearResetIn, user: PrincipalUser, session: SessionDep) -> YearArchiveOut:
    """Saves the enrollment as PDF and Excel, then clears enrollments, waitlists and attendance (all or nothing)."""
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
    return _file(archive["pdf"], archive["filename"], PDF)


@router.get("/archives/{archive_id}/xlsx")
async def download_year_archive_excel(archive_id: int, user: PrincipalUser, session: SessionDep) -> Response:
    archive = await report.get_archive(session, archive_id)
    if archive is None or archive["xlsx"] is None:
        raise not_found("Excel file")
    return _file(archive["xlsx"], students_filename(archive["created_at"]), XLSX)
