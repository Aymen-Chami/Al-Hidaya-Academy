"""Safety information, children waiting to be removed or linked, announcements, and the Excel import."""

import asyncio

from fastapi import APIRouter, Request, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.api.deps import AdminUser, CanTeachUser, CurrentUser, PrincipalUser, SessionDep, actor
from app.api.uploads import read_upload
from app.core import clock
from app.core.errors import bad_request, not_found
from app.models import school_info_t, students_t
from app.models.enums import ADMIN_ROLES, Role
from app.schemas.communication import CreatedOut
from app.schemas.school import (
    AnnouncementEditIn,
    AnnouncementIn,
    AnnouncementOut,
    AudienceCountsOut,
    ClassSafetyOut,
    ImportIn,
    ImportPreviewOut,
    ImportResultOut,
    InsightsOut,
    LinkIn,
    RemovalDecisionIn,
    RemovalRequestOut,
    SafetyIn,
    SafetyOut,
    SchoolInfoIn,
    SchoolInfoOut,
    StudentImportIn,
    StudentImportOut,
    UnlinkedOut,
)
from app.services.attendance_xlsx import open_workbook, read_attendance
from app.services.engine import announcements, imports, people
from app.services.engine.tx import engine_tx
from app.services.queries import insights, reports, school
from app.services.students_xlsx import read_students

router = APIRouter(tags=["school"])

# ---------------------------------------------------------------- safety information


@router.get("/safety/students/{student_id}")
async def get_student_safety(student_id: int, user: CurrentUser, session: SessionDep) -> SafetyOut | None:
    """For the parent and staff. Teachers use the class list."""
    owner = await session.execute(select(students_t.c.family_id).where(students_t.c.id == student_id))
    row = owner.first()
    if row is None or (row.family_id != user.id and user.role not in ADMIN_ROLES):
        raise not_found("Student")
    found = await school.get_safety(session, student_id)
    return SafetyOut.model_validate(found) if found else None


@router.put("/safety/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def save_student_safety(student_id: int, body: SafetyIn, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await people.save_safety(tx, actor(user), student_id, body.model_dump(), as_staff=user.role in ADMIN_ROLES)


@router.get("/safety/classes/{class_id}")
async def get_class_safety(class_id: int, user: CanTeachUser, session: SessionDep) -> list[ClassSafetyOut]:
    teacher_id = None if user.role in ADMIN_ROLES else user.id
    rows = await school.class_safety(session, class_id, teacher_id=teacher_id)
    if rows is None:
        raise not_found("Class")
    return [ClassSafetyOut.model_validate(r) for r in rows]


# ---------------------------------------------------------------- removal requests and linking


@router.get("/admin/removals")
async def list_removal_requests(user: PrincipalUser, session: SessionDep) -> list[RemovalRequestOut]:
    return [RemovalRequestOut.model_validate(r) for r in await school.removal_requests(session)]


@router.post("/admin/removals/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
async def decide_removal(student_id: int, body: RemovalDecisionIn, user: PrincipalUser) -> None:
    """Approving deletes the child with their attendance, progress and safety information."""
    async with engine_tx() as tx:
        await people.decide_removal(tx, actor(user), student_id, approve=body.approve)


@router.get("/admin/unlinked-students")
async def list_unlinked_students(user: AdminUser, session: SessionDep) -> list[UnlinkedOut]:
    return [UnlinkedOut.model_validate(s) for s in await school.unlinked_students(session)]


@router.post("/admin/students/{student_id}/link", status_code=status.HTTP_204_NO_CONTENT)
async def link_student(student_id: int, body: LinkIn, user: AdminUser) -> None:
    async with engine_tx() as tx:
        await people.link_to_family(tx, actor(user), student_id, body.family_id)


# ---------------------------------------------------------------- announcements


@router.get("/announcements")
async def list_announcements(user: CurrentUser, session: SessionDep) -> list[AnnouncementOut]:
    rows = await school.announcements_for(session, user.id, is_admin=user.role in ADMIN_ROLES)
    return [AnnouncementOut.model_validate(r) for r in rows]


@router.get("/announcements/audiences")
async def count_audiences(user: CanTeachUser, session: SessionDep) -> AudienceCountsOut:
    """Who this person can write to, and how many people each choice would email."""
    teacher_id = None if user.role in ADMIN_ROLES else user.id
    return AudienceCountsOut.model_validate(await school.audience_counts(session, teacher_id=teacher_id))


@router.post("/announcements", status_code=status.HTTP_201_CREATED)
async def post_announcement(body: AnnouncementIn, user: CanTeachUser) -> CreatedOut:
    """Shows it in the app and emails everyone it's for. Teachers can write to their own classes only."""
    async with engine_tx() as tx:
        return CreatedOut(id=await announcements.post(tx, actor(user), **body.model_dump()))


@router.post("/announcements/test", status_code=status.HTTP_204_NO_CONTENT)
async def test_announcement(body: AnnouncementEditIn, user: CanTeachUser) -> None:
    """Emails it to the person writing it, and nobody else, to see how it looks."""
    async with engine_tx() as tx:
        tx.email(user.email, "announcement", title=f"Test: {body.title}", body=body.body)


@router.put("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
async def edit_announcement(announcement_id: int, body: AnnouncementEditIn, user: CanTeachUser) -> None:
    """Corrects what the app shows. Nothing is emailed again."""
    async with engine_tx() as tx:
        await announcements.edit(tx, actor(user), announcement_id, **body.model_dump())


@router.delete("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_announcement(announcement_id: int, user: CanTeachUser) -> None:
    async with engine_tx() as tx:
        await announcements.remove(tx, actor(user), announcement_id)


# ---------------------------------------------------------------- front page and charts


@router.get("/school-info")
async def get_school_info(session: SessionDep) -> SchoolInfoOut:
    row = (await session.execute(select(school_info_t))).mappings().first()
    return SchoolInfoOut.model_validate(dict(row)) if row else SchoolInfoOut()


@router.put("/school-info", status_code=status.HTTP_204_NO_CONTENT)
async def save_school_info(body: SchoolInfoIn, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        values = {**body.model_dump(), "updated_at": clock.utcnow()}
        stmt = pg_insert(school_info_t).values(id=1, **values)
        await tx.session.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=values))
        tx.audit(actor(user), "school_info.saved", "school_info", 1)


@router.get("/admin/insights")
async def get_insights(user: AdminUser, session: SessionDep) -> InsightsOut:
    """Totals for the charts on Home. Tuition is included for the Principal only."""
    principal = user.role == Role.PRINCIPAL
    return InsightsOut.model_validate(
        {
            "attendance": await insights.attendance_by_day(session),
            "classes": await insights.class_sizes(session),
            "follow_up": await reports.follow_up(session),
            "followed_up": await reports.followed_up(session),
            "latest_day": await reports.latest_day(session),
            "missing_safety": await reports.missing_safety(session),
            "tuition": await insights.tuition_by_month(session) if principal else None,
            "quarter_tuition": await reports.quarter_tuition(session) if principal else None,
        }
    )


# ---------------------------------------------------------------- Excel import


@router.post("/admin/import/preview")
async def preview_import(request: Request, user: PrincipalUser, session: SessionDep) -> ImportPreviewOut:
    """Send the .xlsx file as the request body. Nothing is saved; the file isn't kept."""
    content = await read_upload(request)

    def read():
        book = open_workbook(content)
        return read_attendance(book), read_students(book)

    attendance, students = await asyncio.to_thread(read)
    if not attendance.tables and students is None:
        raise bad_request(
            "NOTHING_TO_IMPORT",
            "No students were found. A student list needs a heading row with First name and Last name. An attendance "
            'table needs one with the period ("Period 1" or "All periods") and the dates.',
        )
    return ImportPreviewOut.model_validate(await imports.preview(session, attendance, students))


@router.post("/admin/import")
async def run_import(body: ImportIn, user: PrincipalUser) -> ImportResultOut:
    """Imports the (possibly adjusted) preview. All or nothing, except students reported as skipped."""
    async with engine_tx() as tx:
        result = await imports.run_import(tx, actor(user), body.model_dump()["tables"])
    return ImportResultOut.model_validate(result)


@router.post("/admin/import/students")
async def run_student_import(body: StudentImportIn, user: PrincipalUser) -> StudentImportOut:
    """Imports the (possibly adjusted) student list. All or nothing, except students reported as skipped."""
    async with engine_tx() as tx:
        result = await imports.import_students(tx, actor(user), body.model_dump()["groups"])
    return StudentImportOut.model_validate(result)
