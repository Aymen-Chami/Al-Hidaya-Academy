"""Notices children joining and leaving the school, by comparing today's list with what was last seen.
Doing it this way catches every route in and out: approvals, imports, drops, removals, resets."""

from sqlalchemy import insert, select

from app.core import clock
from app.models import enrollment_changes_t, enrollments_t
from app.models.enums import EnrollmentStatus
from app.services.engine.tx import EngineTx


async def record_changes(tx: EngineTx, *, counted: bool = True) -> None:
    log = enrollment_changes_t
    latest = (
        select(log.c.student_id, log.c.joined).distinct(log.c.student_id).order_by(log.c.student_id, log.c.id.desc())
    )
    seen = {r.student_id: r.joined for r in await tx.session.execute(latest)}
    here = select(enrollments_t.c.student_id).where(enrollments_t.c.status == EnrollmentStatus.APPROVED).distinct()
    now_in = set((await tx.session.execute(here)).scalars())
    before = {sid for sid, joined in seen.items() if joined}
    # The very first list isn't news: those children were already here.
    counted = counted and bool(seen)
    rows = [
        {"student_id": sid, "day": clock.school_today(), "joined": sid in now_in, "counted": counted}
        for sid in sorted(now_in ^ before)
    ]
    if rows:
        await tx.session.execute(insert(log).values(rows))
