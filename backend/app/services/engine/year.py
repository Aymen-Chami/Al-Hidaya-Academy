"""Start a new school year: save the enrollment as a PDF and an Excel file, then clear the year's data.

Both happen in one transaction under the engine lock, so nothing can be cleared that isn't in the
saved files, and if a file can't be made nothing is cleared.
"""

import asyncio

from sqlalchemy import delete, insert

from app.core import clock
from app.models import archives_t, attendance_t, enrollments_t, waitlist_t
from app.services.engine.enrollment_log import record_changes
from app.services.engine.tx import Actor, EngineTx
from app.services.queries.report import all_marks, enrollment_report
from app.services.report_pdf import render_enrollment_pdf, report_filename
from app.services.students_xlsx import render_students_xlsx


async def reset_year(tx: EngineTx, actor: Actor) -> int:
    """Clears every enrollment, waitlist entry and attendance mark. Children, family accounts,
    classes and teacher assignments stay. Returns the id of the saved archive."""
    now = clock.utcnow()
    await record_changes(tx)
    report = await enrollment_report(tx.session)
    # Drawn in a thread: other people can keep using the app meanwhile.
    pdf = await asyncio.to_thread(render_enrollment_pdf, report, now)
    xlsx = await asyncio.to_thread(render_students_xlsx, report, await all_marks(tx.session))
    archive_id = (
        await tx.session.execute(
            insert(archives_t)
            .values(
                filename=report_filename(now),
                pdf=pdf,
                xlsx=xlsx,
                student_count=report["student_count"],
                enrollment_count=report["enrollment_count"],
                created_by=actor.id,
                created_at=now,
            )
            .returning(archives_t.c.id)
        )
    ).scalar_one()
    cleared = {
        name: (await tx.session.execute(delete(table))).rowcount
        for name, table in (("attendance", attendance_t), ("waitlist", waitlist_t), ("enrollments", enrollments_t))
    }
    await record_changes(tx, counted=False)  # everyone leaves on paper only
    tx.audit(actor, "year.reset", "year_archive", archive_id, cleared=cleared)
    return archive_id
