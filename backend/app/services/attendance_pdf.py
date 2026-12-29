"""Renders the quarterly attendance report: a summary, then one students by dates grid per class."""

from datetime import date

from fpdf.fonts import FontFace

from app.models.enums import AttendanceStatus, Period
from app.services.pdf_base import HEADINGS, SchoolPDF

QUARTERS = {1: "First Quarter", 2: "Second Quarter", 3: "Third Quarter", 4: "Fourth Quarter"}
DATES_PER_TABLE = 16  # as many as fit across the page; longer ranges continue in another table
MARKS = {
    AttendanceStatus.ON_TIME: ("✓", FontFace(color=(15, 122, 74), fill_color=(221, 245, 232))),
    AttendanceStatus.TARDY: ("T", FontFace(color=(138, 83, 0), fill_color=(255, 241, 214))),
    AttendanceStatus.ABSENT: ("A", FontFace(color=(198, 47, 58), fill_color=(253, 231, 233))),
    AttendanceStatus.OTHER: ("O", FontFace(color=(85, 85, 106), fill_color=(237, 237, 244))),
}
TOTALS = ("On time", "Tardy", "Absent", "Other", "Rate")


def attendance_rate(counts: dict[AttendanceStatus, int]) -> str:
    """Days attended (on time or tardy) out of days counted. "Other" days don't count either way."""
    came = counts[AttendanceStatus.ON_TIME] + counts[AttendanceStatus.TARDY]
    counted = came + counts[AttendanceStatus.ABSENT]
    return f"{round(100 * came / counted)}%" if counted else "–"


def count_marks(marks: list[AttendanceStatus]) -> dict[AttendanceStatus, int]:
    return {s: marks.count(s) for s in AttendanceStatus}


def _totals(counts: dict[AttendanceStatus, int]) -> list[str]:
    return [*(str(counts[s]) for s in AttendanceStatus), attendance_rate(counts)]


def _span(start: date, end: date) -> str:
    return f"{start:%B} {start.day}, {start.year} to {end:%B} {end.day}, {end.year}"


def render_attendance_pdf(classes: list[dict], *, start: date, end: date, quarter: int | None) -> bytes:
    title = f"{QUARTERS[quarter]} Attendance" if quarter else "Attendance Report"
    pdf = SchoolPDF(title, landscape=True)
    pdf.line_of_text("Sunday School", 11, gray=90)
    pdf.line_of_text(title, 18, bold=True)
    pdf.line_of_text(_span(start, end), 10)
    pdf.ln(1)
    pdf.line_of_text(
        "✓ on time, T tardy, A absent, O other, blank = not marked. "
        "Rate = days on time or tardy, out of all days except Other and unmarked.",
        8,
        gray=90,
    )
    if not classes:
        pdf.ln(5)
        pdf.line_of_text("No attendance was taken between these dates.", 11)
        return bytes(pdf.output())

    if len(classes) > 1:
        _summary(pdf, classes)
        pdf.add_page()
    for i, cls in enumerate(classes):
        if i:
            pdf.ln(6)
        pdf.keep_together(45)
        _class_grid(pdf, cls)
    return bytes(pdf.output())


def _summary(pdf: SchoolPDF, classes: list[dict]) -> None:
    pdf.ln(4)
    pdf.line_of_text("Summary by class", 12, bold=True)
    pdf.ln(1.5)
    pdf.set_font("DejaVu", size=8)
    pdf.set_text_color(20)
    everyone: list[AttendanceStatus] = []
    with pdf.table(
        col_widths=(30, 74, 42, 20, 18, 16, 16, 16, 16, 16),
        text_align=("LEFT", "LEFT", "LEFT", *["CENTER"] * 7),
        line_height=4.6,
        padding=1,
        headings_style=HEADINGS,
    ) as table:
        table.row(("Period", "Class", "Teacher", "Students", "Dates", *TOTALS))
        for c in classes:
            marks = [m for s in c["students"] for m in s["marks"].values()]
            everyone += marks
            table.row(
                (
                    Period(c["period"]).label,
                    c["name"],
                    c["teacher"] or "No teacher",
                    str(len(c["students"])),
                    str(len(c["days"])),
                    *_totals(count_marks(marks)),
                )
            )
        table.row(("All classes", "", "", "", "", *_totals(count_marks(everyone))), style=FontFace(emphasis="BOLD"))


def _class_grid(pdf: SchoolPDF, cls: dict) -> None:
    pdf.line_of_text(cls["name"], 12, bold=True)
    pdf.line_of_text(f"{Period(cls['period']).label}  |  {cls['teacher'] or 'No teacher'}", 9, gray=90)
    pdf.ln(1.5)
    chunks = [cls["days"][i : i + DATES_PER_TABLE] for i in range(0, len(cls["days"]), DATES_PER_TABLE)]
    for n, days in enumerate(chunks):
        last = n == len(chunks) - 1
        if n:
            pdf.ln(3)
        pdf.set_font("DejaVu", size=7.5)
        pdf.set_text_color(20)
        widths = (52, *[9] * len(days), *([13] * len(TOTALS) if last else []))
        with pdf.table(
            col_widths=widths,
            width=sum(widths),
            align="LEFT",
            text_align=("LEFT", *["CENTER"] * (len(widths) - 1)),
            line_height=4.4,
            padding=(0.7, 0.3),
            headings_style=HEADINGS,
        ) as table:
            table.row(("Student", *(f"{d.month}/{d.day}" for d in days), *(TOTALS if last else ())))
            for s in cls["students"]:
                row = table.row()
                row.cell(f"{s['first_name']} {s['last_name']}" + (" (left class)" if s["left"] else ""))
                for d in days:
                    mark = s["marks"].get(d)
                    text, style = MARKS[mark] if mark else ("", None)
                    row.cell(text, style=style)
                if last:
                    for value in _totals(count_marks(list(s["marks"].values()))):
                        row.cell(value)
    if cls["notes"]:
        pdf.ln(2)
        for (day, note), names in sorted(cls["notes"].items()):
            pdf.set_font("DejaVu", size=8)
            pdf.multi_cell(0, 4.4, f"{day:%b} {day.day}, other: {note} ({', '.join(sorted(names))})", align="L")
            pdf.ln(0.5)
