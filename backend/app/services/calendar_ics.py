"""The school calendar as an iCalendar file (RFC 5545), for phones and Google or Outlook calendars."""

from datetime import date, datetime, timedelta


def _text(value: str) -> str:
    out = value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return out.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")


def _fold(line: str) -> str:
    """Lines longer than 75 bytes continue on the next one, after a space."""
    parts, current = [], ""
    for ch in line:
        if len((current + ch).encode()) > (75 if not parts else 74):
            parts.append(current)
            current = ""
        current += ch
    return "\r\n ".join([*parts, current])


def render_ics(entries: list[dict], stamp: datetime) -> str:
    """entries: {uid, title, first_day, last_day, details}. Each is an all-day entry."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Al Hidayah Academy//Sunday School//EN",
        "X-WR-CALNAME:Al Hidayah Academy",
    ]
    for e in entries:
        after: date = e["last_day"] + timedelta(days=1)  # the end day isn't included
        lines += [
            "BEGIN:VEVENT",
            f"UID:{e['uid']}@alhidayah",
            f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
            f"DTSTART;VALUE=DATE:{e['first_day']:%Y%m%d}",
            f"DTEND;VALUE=DATE:{after:%Y%m%d}",
            f"SUMMARY:{_text(e['title'])}",
            *([f"DESCRIPTION:{_text(e['details'])}"] if e["details"] else []),
            "TRANSP:TRANSPARENT",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(map(_fold, lines)) + "\r\n"
