"""Reads the school's attendance workbook.

One sheet per teacher. On it, one table per period: a heading row with the period in column A and the
Sundays across, then a row per student with On Time / Tardy / Absent / Other under each date. Anything
else on the sheet (titles, counters, transition times) is skipped, and so are rows hidden in Excel."""

import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.core.errors import bad_request
from app.models.enums import AttendanceStatus, Period

MAX_BYTES = 5 * 1024 * 1024
MAX_UNZIPPED = 60 * 1024 * 1024
MAX_ROWS, MAX_COLUMNS = 1000, 120
MARKS = {
    "on time": AttendanceStatus.ON_TIME,
    "tardy": AttendanceStatus.TARDY,
    "absent": AttendanceStatus.ABSENT,
    "other": AttendanceStatus.OTHER,
}
_PERIOD = re.compile(r"^\s*(?:period\s*([123])|all\s+periods?)\s*$", re.IGNORECASE)


@dataclass
class SheetTable:
    sheet: str
    period: Period
    students: list[dict] = field(default_factory=list)  # {"name", "marks": {date: status}}


@dataclass
class Workbook:
    tables: list[SheetTable] = field(default_factory=list)
    hidden_rows: int = 0
    unknown_marks: dict[str, int] = field(default_factory=dict)


def _unreadable():
    return bad_request("UNREADABLE_FILE", "That file couldn't be read. Upload the attendance workbook (.xlsx).")


def read_workbook(content: bytes) -> Workbook:
    if len(content) > MAX_BYTES:
        raise bad_request("FILE_TOO_LARGE", "That file is too large. The limit is 5 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise bad_request("FILE_TOO_LARGE", "That file is too large to read.")
        book = load_workbook(io.BytesIO(content), data_only=True)
    except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError, OSError) as exc:
        raise _unreadable() from exc

    out = Workbook()
    for sheet in book.worksheets:
        table: SheetTable | None = None
        dates: dict[int, date] = {}
        rows = sheet.iter_rows(max_row=min(sheet.max_row, MAX_ROWS), max_col=min(sheet.max_column, MAX_COLUMNS))
        for number, row in enumerate(rows, start=1):
            first, values = row[0].value, [c.value for c in row]
            heading = _PERIOD.match(first) if isinstance(first, str) else None
            if heading:
                dates = {i: v.date() for i, v in enumerate(values) if isinstance(v, datetime)}
                table = SheetTable(sheet.title.strip(), Period(heading[1]) if heading[1] else Period.YEAR)
                if dates:
                    out.tables.append(table)
                continue
            if table is None or not isinstance(first, str) or not first.strip():
                continue
            marks, unknown = {}, []
            for i, day in dates.items():
                text = " ".join(str(values[i] or "").split())
                if not text:
                    continue
                if status := MARKS.get(text.lower()):
                    marks[day] = status
                else:
                    unknown.append(text[:40])
            if not marks:  # not a student: a counter or a note such as "Transition"
                continue
            for text in unknown:
                out.unknown_marks[text] = out.unknown_marks.get(text, 0) + 1
            if sheet.row_dimensions[number].hidden:
                out.hidden_rows += 1
                continue
            table.students.append({"name": " ".join(first.split()), "marks": marks})
    out.tables = [t for t in out.tables if t.students]
    if not out.tables:
        raise bad_request(
            "NOTHING_TO_IMPORT",
            "No attendance tables were found. Each table needs a heading row with the period "
            '("Period 1" or "All periods") and the dates.',
        )
    return out


def split_name(name: str) -> tuple[str, str]:
    """ "Mary Ann Lee" -> ("Mary Ann", "Lee"). A single name gets a placeholder to fix later."""
    parts = name.split()
    return (" ".join(parts[:-1])[:80], parts[-1][:80]) if len(parts) > 1 else (name[:80], "(last name?)")
