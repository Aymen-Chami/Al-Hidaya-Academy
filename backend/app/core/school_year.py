"""The school calendar: September to August, in four quarters. The web app has the same quarters in
schoolQuarters() (src/lib/domain.js); change both together."""

import calendar
from dataclasses import dataclass
from datetime import date

NAMES = {1: "First quarter", 2: "Second quarter", 3: "Third quarter", 4: "Fourth quarter"}
_MONTHS = {1: (9, 12), 2: (1, 3), 3: (4, 6), 4: (7, 8)}


@dataclass(frozen=True)
class Span:
    start: date
    end: date
    label: str


def month_of(day: date) -> Span:
    last = calendar.monthrange(day.year, day.month)[1]
    return Span(day.replace(day=1), day.replace(day=last), f"{day:%B %Y}")


def next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def quarter_of(day: date) -> Span:
    number = next(n for n, (a, b) in _MONTHS.items() if a <= day.month <= b)
    a, b = _MONTHS[number]
    start = date(day.year, a, 1)
    return Span(
        start, month_of(date(day.year, b, 1)).end, f"{NAMES[number]} ({start:%b} to {date(day.year, b, 1):%b %Y})"
    )


def school_year_of(day: date) -> Span:
    first = day.year if day.month >= 9 else day.year - 1
    return Span(date(first, 9, 1), date(first + 1, 8, 31), f"{first}-{first + 1}")
