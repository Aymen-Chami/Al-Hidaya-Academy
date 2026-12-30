"""The student report as a PDF."""

from app.core import clock
from app.models.enums import StarReason
from app.services.pdf_base import HEADINGS, SchoolPDF

LEVELS = {1: "Starting", 2: "Developing", 3: "On track", 4: "Mastered"}
REASONS = {StarReason.BEHAVIOR: "Behavior", StarReason.CLASSWORK: "Class work"}


def _day(moment) -> str:
    local = moment.astimezone(clock.school_now().tzinfo)
    return f"{local:%b} {local.day}, {local.year}"


def render_student_pdf(report: dict) -> bytes:
    student = report["student"]
    name = f"{student['first_name']} {student['last_name']}"
    pdf = SchoolPDF(f"Student report: {name}")
    start, end = report["start"], report["end"]
    pdf.line_of_text("Student report", 11, gray=90)
    pdf.line_of_text(name, 18, bold=True)
    pdf.line_of_text(f"{start:%B} {start.day}, {start.year} to {end:%B} {end.day}, {end.year}", 10)

    def section(title: str) -> None:
        pdf.ln(5)
        pdf.keep_together(30)
        pdf.line_of_text(title, 12, bold=True)
        pdf.ln(1.5)

    def table(headings: tuple[str, ...], widths: tuple[int, ...], rows: list[tuple[str, ...]], empty: str) -> None:
        if not rows:
            pdf.line_of_text(empty, 9, gray=90)
            return
        pdf.set_font("DejaVu", size=8.5)
        pdf.set_text_color(20)
        with pdf.table(
            col_widths=widths, text_align="LEFT", line_height=4.8, padding=1.2, headings_style=HEADINGS
        ) as t:
            for cells in (headings, *rows):
                t.row(cells)

    a, p = report["attendance"], report["points"]
    section("Attendance")
    rate = f"{a['rate']}%" if a["rate"] is not None else "–"
    table(
        ("On time", "Tardy", "Absent", "Attendance rate"),
        (1, 1, 1, 1),
        [(str(a["on_time"]), str(a["tardy"]), str(a["absent"]), rate)],
        "",
    )
    section("Stars and points")
    table(
        ("Stars in these dates", "Stars in total", "Points earned", "Points used", "Points left"),
        (1, 1, 1, 1, 1),
        [
            tuple(
                str(n)
                for n in (report["stars_in_range"], p["stars"], p["points_earned"], p["points_used"], p["points_left"])
            )
        ],
        "",
    )
    pdf.ln(1)
    pdf.line_of_text("Every 5 stars make 1 point. Points can be exchanged for prizes in class.", 8, gray=90)
    if report["redemptions"]:
        pdf.ln(2)
        table(
            ("Date", "Prize", "Points"),
            (30, 130, 20),
            [(_day(r["created_at"]), r["prize"], str(r["points"])) for r in report["redemptions"]],
            "",
        )
    section("Progress")
    table(
        ("Class", "Working on", "Started at", "Now", "Teacher's note"),
        (45, 50, 25, 25, 55),
        [
            (
                s["class_name"],
                s["name"],
                LEVELS[s["history"][0]["level"]],
                LEVELS[s["history"][-1]["level"]],
                s["history"][-1]["note"] or "",
            )
            for s in report["skills"]
        ],
        "No progress was recorded in these dates.",
    )
    section("Teacher comments")
    table(
        ("Date", "From", "Comment"),
        (28, 45, 127),
        [
            (_day(c["created_at"]), "\n".join(v for v in (c["teacher"], c["class_name"]) if v), c["body"])
            for c in report["comments"]
        ],
        "No comments in these dates.",
    )
    return bytes(pdf.output())
