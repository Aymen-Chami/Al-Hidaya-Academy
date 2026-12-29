"""Single source of "now" so tests can move time (monkeypatch `clock.utcnow`).

Always call it as `clock.utcnow()` rather than importing the function directly.
"""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.core.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def school_now() -> datetime:
    """The wall clock at the school: due dates and weekly reminders follow it, not UTC."""
    return utcnow().astimezone(ZoneInfo(get_settings().school_timezone))


def school_today() -> date:
    return school_now().date()
