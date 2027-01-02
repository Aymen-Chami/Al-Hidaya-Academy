"""Work that runs by the calendar rather than by a click. Called every few minutes by the outbox
worker; each step remembers what it has done, so running it again (or in two processes) is harmless."""

import logging

from app.services.engine.absences import apply_reports
from app.services.engine.attendance import send_absence_alerts
from app.services.engine.checklist import remind_after_class
from app.services.engine.enrollment_log import record_changes
from app.services.engine.events import remind_helpers
from app.services.engine.miss_you import remind_quiet_parents
from app.services.engine.newsletter import email_newsletters, email_staff_copy, remind_teachers
from app.services.engine.tuition import send_reminders, sync_charges
from app.services.engine.tx import engine_tx

log = logging.getLogger(__name__)


async def run_scheduled() -> None:
    for job in (
        apply_reports,
        sync_charges,
        send_reminders,
        remind_after_class,
        remind_teachers,
        email_newsletters,
        email_staff_copy,
        send_absence_alerts,
        remind_helpers,
        remind_quiet_parents,
        record_changes,
    ):
        try:  # one failing job mustn't stop the others
            async with engine_tx() as tx:
                await job(tx)
        except Exception:
            log.exception("Scheduled job %s failed", job.__name__)
