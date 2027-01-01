"""The student report as a PDF."""

from app.core import clock
from app.services.pdf_base import HEADINGS, SchoolPDF

LEVELS = {1: "Starting", 2: "Developing", 3: "On track", 4: "Mastered"}


def _day(moment) -> str:
    local = moment.astimezone(clock.school_now().tzinfo)
    return f"{local:%b} {local.day}, {local.year}"


def render_student_pdf(*reports: dict) -> bytes:
    """One report card, or a whole class's, each starting on a new page."""
    first = reports[0]["student"]
    one = len(reports) == 1
    pdf = SchoolPDF(f"Student report: {first['first_name']} {first['last_name']}" if one else "Student reports")
    for n, report in enumerate(reports):
        if n:
            pdf.add_page()
            pdf.logo()
        _report(pdf, report)
    return bytes(pdf.output())


def _table(pdf: SchoolPDF, headings: tuple[str, ...], widths: tuple[int, ...], rows: list[tuple[str, ...]]) -> None:
    pdf.set_font("DejaVu", size=8.5)
    pdf.set_text_color(20)
    with pdf.table(col_widths=widths, text_align="LEFT", line_height=4.8, padding=1.2, headings_style=HEADINGS) as t:
        for cells in (headings, *rows):
            t.row(cells)


def _attendance(a: dict) -> str:
    if a["rate"] is None:
        return "No attendance recorded"
    return f"Attendance {a['rate']}% ({a['on_time']} on time, {a['tardy']} tardy, {a['absent']} absent)"


def _comment(pdf: SchoolPDF, c: dict) -> None:
    pdf.keep_together(14)
    pdf.ln(1.5)
    pdf.line_of_text(" \u00b7 ".join(v for v in ("Comment", c["teacher"], _day(c["created_at"])) if v), 8, gray=90)
    pdf.line_of_text(c["body"], 9)


def _report(pdf: SchoolPDF, report: dict) -> None:
    student, start, end = report["student"], report["start"], report["end"]
    pdf.line_of_text("Student report", 11, gray=90)
    pdf.line_of_text(f"{student['first_name']} {student['last_name']}", 18, bold=True)
    pdf.line_of_text(f"{start:%B} {start.day}, {start.year} to {end:%B} {end.day}, {end.year}", 10)

    def section(title: str) -> None:
        pdf.ln(5)
        pdf.keep_together(34)
        pdf.line_of_text(title, 12, bold=True)

    p = report["points"]
    section("All classes together")
    pdf.line_of_text(_attendance(report["attendance"]), 9)
    pdf.line_of_text(
        f"Stars: {report['stars_in_range']} in these dates, {p['stars']} in total. "
        f"Points: {p['points_earned']} earned, {p['points_used']} used, {p['points_left']} left.",
        9,
    )

    for c in report["classes"]:
        section(c["name"])
        who = " \u00b7 ".join(v for v in (c["period"].label, c["teacher"]) if v)
        pdf.line_of_text(who, 9, gray=90)
        stars = f". Stars: {c['stars']}" if c["stars"] else ""
        pdf.line_of_text(_attendance(c["attendance"]) + stars, 9)
        pdf.ln(1.5)
        if any(s["history"] for s in c["skills"]):
            rows = [
                (
                    s["name"],
                    LEVELS[s["history"][0]["level"]] if s["history"] else "–",
                    LEVELS[s["history"][-1]["level"]] if s["history"] else "Not set yet",
                    (s["history"][-1]["note"] or "") if s["history"] else "",
                )
                for s in c["skills"]
            ]
            _table(pdf, ("Working on", "Started at", "Now", "Teacher's note"), (65, 28, 28, 79), rows)
        elif not c["comments"]:
            pdf.line_of_text("No progress recorded yet.", 9, gray=90)
        for comment in c["comments"]:
            _comment(pdf, comment)

    if loose := [c for c in report["comments"] if c["class_id"] is None]:
        section("Other comments")
        for comment in loose:
            _comment(pdf, comment)
    if report["redemptions"]:
        section("Prizes")
        pdf.ln(1.5)
        rows = [(_day(r["created_at"]), r["prize"], str(r["points"])) for r in report["redemptions"]]
        _table(pdf, ("Date", "Prize", "Points"), (35, 140, 25), rows)
    pdf.ln(4)
    pdf.line_of_text("Every 5 stars make 1 point. Points can be exchanged for prizes in class.", 8, gray=90)
