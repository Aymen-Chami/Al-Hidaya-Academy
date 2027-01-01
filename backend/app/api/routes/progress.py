"""Student progress. Teachers work with the classes they teach, staff with any; parents read their
own children's reports."""

import asyncio
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.deps import CanTeachUser, CurrentUser, SessionDep, actor
from app.core import clock
from app.core.errors import DomainError, not_found
from app.core.school_year import school_year_of
from app.models import User
from app.models.enums import ADMIN_ROLES
from app.schemas.communication import CreatedOut
from app.schemas.progress import (
    ClassProgressOut,
    ClassStarsIn,
    CommentIn,
    GivenOut,
    LevelIn,
    RedeemIn,
    SkillIn,
    StarsIn,
    StudentReportOut,
    UndoKind,
)
from app.services.engine import progress as engine
from app.services.engine.tx import engine_tx
from app.services.queries import progress
from app.services.student_pdf import render_student_pdf

router = APIRouter(tags=["progress"])
IN_CLASS = "/progress/classes/{class_id}/students/{student_id}"


def is_staff(user: User) -> bool:
    return user.role in ADMIN_ROLES


@router.get("/progress/classes/{class_id}")
async def class_progress(class_id: int, user: CanTeachUser, session: SessionDep) -> ClassProgressOut:
    sheet = await progress.class_progress(session, class_id, teacher_id=None if is_staff(user) else user.id)
    if sheet is None:
        raise not_found("Class")
    return ClassProgressOut.model_validate(sheet)


@router.post("/progress/classes/{class_id}/skills", status_code=status.HTTP_201_CREATED)
async def add_skill(class_id: int, body: SkillIn, user: CanTeachUser) -> CreatedOut:
    """Adds something the class works on, such as Reading or Memorization."""
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.add_skill(tx, actor(user), class_id, body.name))


@router.delete("/progress/skills/{skill_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_skill(skill_id: int, user: CanTeachUser) -> None:
    async with engine_tx() as tx:
        await engine.remove_skill(tx, actor(user), skill_id)


@router.post("/progress/skills/{skill_id}/levels", status_code=status.HTTP_201_CREATED)
async def set_level(skill_id: int, body: LevelIn, user: CanTeachUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(
            id=await engine.set_level(tx, actor(user), skill_id, body.student_id, body.level, body.note or None)
        )


@router.post("/progress/classes/{class_id}/stars", status_code=status.HTTP_201_CREATED)
async def give_class_stars(class_id: int, body: ClassStarsIn, user: CanTeachUser) -> GivenOut:
    """Stars for one value to one or more children at once."""
    async with engine_tx() as tx:
        ids = await engine.give_class_stars(tx, actor(user), class_id, body.student_ids, body.stars, body.reason)
        return GivenOut(ids=ids)


@router.post(IN_CLASS + "/comments", status_code=status.HTTP_201_CREATED)
async def add_comment(class_id: int, student_id: int, body: CommentIn, user: CanTeachUser) -> CreatedOut:
    """The child's parent sees this."""
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.add_comment(tx, actor(user), class_id, student_id, body.body))


@router.post(IN_CLASS + "/stars", status_code=status.HTTP_201_CREATED)
async def give_stars(class_id: int, student_id: int, body: StarsIn, user: CanTeachUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.give_stars(tx, actor(user), class_id, student_id, body.stars, body.reason))


@router.post(IN_CLASS + "/redemptions", status_code=status.HTTP_201_CREATED)
async def redeem_points(class_id: int, student_id: int, body: RedeemIn, user: CanTeachUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.redeem(tx, actor(user), class_id, student_id, body.points, body.prize))


@router.delete("/progress/entries/{kind}/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def undo_entry(kind: UndoKind, entry_id: int, user: CanTeachUser) -> None:
    async with engine_tx() as tx:
        await engine.undo(tx, actor(user), kind, entry_id)


def _dates(start: date | None, end: date | None) -> tuple[date, date]:
    year = school_year_of(clock.school_today())
    start, end = start or year.start, end or year.end
    if not timedelta(0) <= end - start <= timedelta(days=366):
        raise DomainError(
            "INVALID_RANGE", "The end date must be after the start date, within one year.", status_code=422
        )
    return start, end


def _pdf(content: bytes, filename: str) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{filename}.pdf"', "Cache-Control": "no-store"}
    return Response(content, media_type="application/pdf", headers=headers)


@router.get("/progress/classes/{class_id}/reports.pdf")
async def class_reports_pdf(
    class_id: int, user: CanTeachUser, session: SessionDep, start: date | None = None, end: date | None = None
) -> Response:
    """Everyone in the class, one report card after the other. As on the page, a teacher's copy has only
    their own classes' part."""
    start, end = _dates(start, end)
    only = None if is_staff(user) else user.id
    sheet = await progress.class_progress(session, class_id, teacher_id=only)
    if sheet is None:
        raise not_found("Class")
    if not sheet["students"]:
        raise DomainError("NO_STUDENTS", "Nobody is in this class yet.")
    reports = [
        await progress.student_report(session, {**s, "id": s["student_id"]}, start, end, only_teacher_id=only)
        for s in sheet["students"]
    ]
    await session.commit()
    return _pdf(await asyncio.to_thread(render_student_pdf, *reports), f"report-cards-class-{class_id}")


async def _report(
    student_id: int, user: CurrentUser, session: SessionDep, start: date | None = None, end: date | None = None
) -> dict:
    start, end = _dates(start, end)
    student = await progress.may_view(session, student_id, user_id=user.id, is_staff=is_staff(user))
    if student is None:
        raise not_found("Student")
    whole = is_staff(user) or student["family_id"] == user.id
    report = await progress.student_report(session, student, start, end, only_teacher_id=None if whole else user.id)
    for kind in ("stars", "redemptions", "comments"):  # the classes' sections hold the same comments
        for entry in report[kind]:
            entry["can_undo"] = is_staff(user) or entry["created_by"] == user.id
    return report


Report = Annotated[dict, Depends(_report)]


@router.get("/students/{student_id}/report")
async def student_report(report: Report) -> StudentReportOut:
    """Defaults to this school year. A teacher sees their own classes' part of it."""
    return StudentReportOut.model_validate(report)


@router.get("/students/{student_id}/report.pdf")
async def student_report_pdf(report: Report, session: SessionDep) -> Response:
    await session.commit()
    return _pdf(await asyncio.to_thread(render_student_pdf, report), f"student-report-{report['student']['id']}")
