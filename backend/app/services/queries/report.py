"""Everything the enrollment PDF shows, and the list of saved PDFs."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import archives_t, attendance_t, students_t, users_t
from app.models.enums import AttendanceStatus
from app.services.queries.admin import admin_classes, enrollment_queue


async def enrollment_report(session: AsyncSession) -> dict:
    classes = await admin_classes(session)
    rejected = [e for e in await enrollment_queue(session) if e["status"] == "rejected"]

    totals: dict[tuple[int, int], dict[str, int]] = {}
    for r in await session.execute(
        select(
            attendance_t.c.class_id, attendance_t.c.student_id, attendance_t.c.status, func.count().label("n")
        ).group_by(attendance_t.c.class_id, attendance_t.c.student_id, attendance_t.c.status)
    ):
        totals.setdefault((r.class_id, r.student_id), dict.fromkeys(AttendanceStatus, 0))[r.status] = r.n

    # Children who were marked in a class but have since left it: keep their attendance on paper.
    current = {(c["id"], s["student_id"]) for c in classes for s in c["roster"]}
    left = [key for key in totals if key not in current]
    names = {}
    if left:
        for s in await session.execute(
            select(students_t.c.id, students_t.c.first_name, students_t.c.last_name).where(
                students_t.c.id.in_({sid for _, sid in left})
            )
        ):
            names[s.id] = {"first_name": s.first_name, "last_name": s.last_name}
    for c in classes:
        c["rejected"] = [e for e in rejected if e["class_id"] == c["id"]]
        c["left"] = [{"student_id": sid, **names[sid]} for cid, sid in left if cid == c["id"]]

    # Children on file who hold no class.
    placed = {s["student_id"] for c in classes for s in c["roster"]}
    family = users_t.alias("family")
    unplaced = [
        dict(r)
        for r in (
            await session.execute(
                select(students_t.c.id, students_t.c.first_name, students_t.c.last_name, family.c.email.label("email"))
                .outerjoin(family, family.c.id == students_t.c.family_id)
                .order_by(students_t.c.last_name, students_t.c.first_name)
            )
        ).mappings()
        if r["id"] not in placed
    ]
    return {
        "classes": classes,
        "attendance": totals,
        "unplaced": unplaced,
        "student_count": len(placed),
        "enrollment_count": sum(len(c["roster"]) for c in classes),
    }


async def all_marks(session: AsyncSession) -> list[dict]:
    """Every attendance mark of the year, for the Excel file."""
    a, s = attendance_t.c, students_t.c
    rows = await session.execute(
        select(a.class_id, a.student_id, a.day, a.status, a.note, s.first_name, s.last_name).join(
            students_t, s.id == a.student_id
        )
    )
    return [dict(r) for r in rows.mappings()]


async def list_archives(session: AsyncSession) -> list[dict]:
    cols = [c for c in archives_t.c if c.name not in ("pdf", "xlsx")]
    cols.append(archives_t.c.xlsx.is_not(None).label("has_excel"))
    rows = await session.execute(select(*cols).order_by(archives_t.c.id.desc()))
    return [dict(r) for r in rows.mappings()]


async def get_archive(session: AsyncSession, archive_id: int) -> dict | None:
    row = (await session.execute(select(archives_t).where(archives_t.c.id == archive_id))).mappings().first()
    return {**row, "has_excel": row["xlsx"] is not None} if row else None
