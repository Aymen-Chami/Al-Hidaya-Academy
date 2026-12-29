"""The student list as an Excel file: written for the Principal, and read back when it's uploaded.

The first sheet has a row per child and class. After it comes a sheet per class with the day-by-day
attendance, laid out like the school's own workbook so attendance_xlsx.py can read it."""

import io
import re
from dataclasses import dataclass, field
from datetime import datetime

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.workbook.workbook import Workbook as Book

from app.models.enums import AttendanceStatus, Period
from app.services.attendance_xlsx import SINGLE_NAME, split_name

SHEET = "Students"
COLUMNS = (
    ("First name", 18),
    ("Last name", 18),
    ("Class", 30),
    ("Period", 13),
    ("Parent email", 32),
    ("Parent name", 24),
    ("Parent phone", 17),
    ("Teacher", 22),
    ("Status", 14),
    ("On time", 9),
    ("Tardy", 9),
    ("Absent", 9),
    ("Other", 9),
    ("Student no.", 12),  # tells two children with the same name apart when the list comes back
)
MARK_WORDS = {
    AttendanceStatus.ON_TIME: "On Time",
    AttendanceStatus.TARDY: "Tardy",
    AttendanceStatus.ABSENT: "Absent",
    AttendanceStatus.OTHER: "Other",
}
PLACED = ("", "approved", "pending")  # any other status (waitlist, left…) adds the child without the class
MAX_ROWS = 3000

_HEADINGS = {
    "first name": "first",
    "last name": "last",
    "student": "name",
    "student name": "name",
    "name": "name",
    "class": "class",
    "class name": "class",
    "period": "period",
    "parent email": "email",
    "email": "email",
    "status": "status",
    "student no.": "number",
}
_BAD_TITLE = re.compile(r"[\[\]:*?/\\']")


def students_filename(now: datetime) -> str:
    return f"al-hidayah-students-{now:%Y-%m-%d}.xlsx"


# ---------------------------------------------------------------- writing


def _put(ws, row: int, column: int, value) -> None:
    cell = ws.cell(row, column, value)
    if isinstance(value, str):
        cell.data_type = "s"  # a name that starts with "=" stays text, never a formula


def _heading(ws, row: int, columns: int) -> None:
    for cell in ws[row][:columns]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1A2445")


def _title(text: str, used: set[str]) -> str:
    """A sheet name Excel accepts: 31 characters at most, and different from the others."""
    base = _BAD_TITLE.sub(" ", text).strip() or "Class"
    title, n = base[:31].strip(), 2
    while title.lower() in used:
        title, n = f"{base[:26].strip()} ({n})", n + 1
    used.add(title.lower())
    return title


def _rows(report: dict) -> list[tuple]:
    def row(child: dict, cls: dict | None, status: str, family: dict | None, email: str | None = None) -> tuple:
        marks = report["attendance"].get((cls["id"], child["student_id"]), {}) if cls else {}
        return (
            child["first_name"],
            child["last_name"],
            cls["name"] if cls else None,
            Period(cls["period"]).label if cls else None,
            family["email"] if family else email,
            f"{family['first_name']} {family['last_name']}" if family else None,
            family["phone"] if family else None,
            cls["teacher"]["label"] if cls and cls["teacher"] else None,
            status,
            *(marks.get(s, 0) if cls else None for s in MARK_WORDS),
            child["student_id"],
        )

    rows = []
    for cls in report["classes"]:
        rows += [row(s, cls, s["status"].capitalize(), s["family"]) for s in cls["roster"]]
        rows += [row(w, cls, f"Waitlist {w['position']}", w["family"]) for w in cls["waitlist"]]
        listed = {s["student_id"] for s in (*cls["roster"], *cls["waitlist"])}
        rows += [row(s, cls, "Left class", None) for s in cls["left"] if s["student_id"] not in listed]
    seen = {r[-1] for r in rows}
    for s in report["unplaced"]:
        if s["id"] not in seen:
            rows.append(row({**s, "student_id": s["id"]}, None, "No class", None, s["email"]))
    return sorted(rows, key=lambda r: (r[1].lower(), r[0].lower(), r[3] or ""))


def render_students_xlsx(report: dict | None, marks: list[dict]) -> bytes:
    """`report` is queries/report.py's enrollment_report; None makes an empty file to fill in."""
    book = Workbook()
    ws = book.active
    ws.title = SHEET
    for i, (name, width) in enumerate(COLUMNS, start=1):
        _put(ws, 1, i, name)
        ws.column_dimensions[get_column_letter(i)].width = width
    _heading(ws, 1, len(COLUMNS))
    ws.freeze_panes = "C2"
    if report:
        for n, row in enumerate(_rows(report), start=2):
            for i, value in enumerate(row, start=1):
                _put(ws, n, i, value)
        ws.auto_filter.ref = ws.dimensions

    used = {SHEET.lower()}
    for cls in report["classes"] if report else ():
        mine = [m for m in marks if m["class_id"] == cls["id"]]
        if not mine:
            continue
        sheet = book.create_sheet(_title(cls["name"], used))
        days = sorted({m["day"] for m in mine})
        children = sorted({(m["last_name"], m["first_name"], m["student_id"]) for m in mine}, key=_by_name)
        _put(sheet, 1, 1, cls["name"])
        sheet["A1"].font = Font(bold=True, size=13)
        _put(sheet, 2, 1, Period(cls["period"]).label)
        for i, day in enumerate(days, start=2):
            sheet.cell(2, i, datetime(day.year, day.month, day.day)).number_format = "mmm d, yyyy"
            sheet.column_dimensions[get_column_letter(i)].width = 14
        _heading(sheet, 2, len(days) + 1)
        sheet.column_dimensions["A"].width = 28
        sheet.freeze_panes = "B3"
        line = {student_id: n for n, (_, _, student_id) in enumerate(children, start=3)}
        for last, first, student_id in children:
            _put(sheet, line[student_id], 1, f"{first} {last}")
        column = {day: i for i, day in enumerate(days, start=2)}
        for m in mine:
            cell = sheet.cell(line[m["student_id"]], column[m["day"]], MARK_WORDS[m["status"]])
            if m["note"]:
                cell.comment = Comment(m["note"], "Al Hidayah Academy")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _by_name(child: tuple[str, str, int]) -> tuple:
    return child[0].lower(), child[1].lower(), child[2]


# ---------------------------------------------------------------- reading


@dataclass
class StudentList:
    groups: dict[tuple[str, Period | None], list[dict]] = field(default_factory=dict)  # (class name, period)
    hidden_rows: int = 0
    without_class: int = 0  # had a class, but only waited for it or had left it


def _text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split()) if value is not None else ""


def _period(text: str) -> Period | None:
    if match := re.fullmatch(r"(?:period\s*)?([123])", text, re.IGNORECASE):
        return Period(match[1])
    return Period.YEAR if re.fullmatch(r"all(\s+periods?)?|year", text, re.IGNORECASE) else None


def read_students(book: Book) -> StudentList | None:
    """The student list in a workbook, or None when no sheet has the headings for one."""
    for ws in book.worksheets:
        columns: dict[str, int] = {}
        out = StudentList()
        spelling: dict[str, str] = {}  # "arabic" and "Arabic" are one class
        for number, row in enumerate(ws.iter_rows(max_row=min(ws.max_row, MAX_ROWS), max_col=40), start=1):
            values = [_text(c.value) for c in row]
            if not columns:
                found: dict[str, int] = {}
                for i, v in enumerate(values):
                    if key := _HEADINGS.get(v.lower()):
                        found.setdefault(key, i)
                if {"first", "last"} <= found.keys() or {"name", "class"} <= found.keys():
                    columns = found
                elif number >= 10:
                    break
                continue

            def cell(key: str, *, values: list[str] = values, columns: dict[str, int] = columns) -> str:
                return values[columns[key]] if key in columns else ""

            first, last = (cell("first"), cell("last")) if "first" in columns else split_name(cell("name"))
            if (not first and not last) or (not first and last == SINGLE_NAME):
                continue
            if ws.row_dimensions[number].hidden:
                out.hidden_rows += 1
                continue
            name, period = cell("class")[:120], _period(cell("period"))
            if name and cell("status").lower() not in PLACED:
                out.without_class += 1
                name = ""
            name = spelling.setdefault(name.lower(), name)
            email = cell("email").lower()
            number = cell("number")
            student = {
                "number": int(number) if number.isdecimal() and len(number) < 10 else None,
                "first_name": (first or last)[:80],
                "last_name": (last if first and last else SINGLE_NAME)[:80],
                "email": email if "@" in email and len(email) <= 254 else None,
            }
            group = out.groups.setdefault((name, period if name else None), [])
            if student not in group:
                group.append(student)
        if out.groups:
            return out
    return None
