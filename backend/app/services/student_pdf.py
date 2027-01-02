"""The student report as a PDF."""

from pathlib import Path

from app.core import clock
from app.models.enums import GROWTH
from app.services.pdf_base import HEADINGS, SchoolPDF

VALUES = Path(__file__).parents[1] / "assets" / "values"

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


def _values(pdf: SchoolPDF, values: list[dict]) -> None:
    """The six badges in a row, with the stars under each. One without stars yet is faded."""
    size, gap = 27.0, (pdf.epw - 6 * 27.0) / 5
    pdf.keep_together(size + 12)
    pdf.ln(1.5)
    top = pdf.get_y()
    for n, v in enumerate(values):
        x = pdf.l_margin + n * (size + gap)
        with pdf.local_context(fill_opacity=1.0 if v["stars"] else 0.35):
            pdf.image(VALUES / f"{v['value']}.png", x=x, y=top, w=size, alt_text=GROWTH[v["value"]])
        pdf.set_xy(x, top + size + 1)
        pdf.set_font("DejaVu", "B", 11)
        pdf.set_text_color(20 if v["stars"] else 140)
        pdf.cell(size, 5, f"{v['stars']} \u2605", align="C")
    pdf.set_text_color(20)
    pdf.set_y(top + size + 8)


def _report(pdf: SchoolPDF, report: dict) -> None:
    student, start, end = report["student"], report["start"], report["end"]
    pdf.line_of_text("Student report", 11, gray=90)
    pdf.line_of_text(f"{student['first_name']} {student['last_name']}", 18, bold=True)
    pdf.line_of_text(f"{start:%B} {start.day}, {start.year} to {end:%B} {end.day}, {end.year}", 10)

    def section(title: str) -> None:
        pdf.ln(5)
        pdf.keep_together(34)
        pdf.line_of_text(title, 12, bold=True)

    p, growth = report["points"], report["growth"]
    section("Growing in our values")
    pdf.line_of_text("Stars for each value in these dates.", 9, gray=90)
    _values(pdf, growth["values"])
    in_dates = report["stars_in_range"]
    lines = [
        f"Stars: {growth['week']} this week, {in_dates} in these dates, {growth['year']} this school year.",
        f"Points: {p['points_earned']} earned, {p['points_used']} used, {p['points_left']} left.",
        "Every 5 stars make 1 point. Points can be exchanged for prizes in class.",
    ]
    if home := sum(v["home"] for v in growth["values"]):
        lines.append(f"Home stars from the parents: {home}. They don't make points.")
    if growth["other"]:
        lines.append(f"{growth['other']} of the stars in these dates were given before we used the values.")
    pdf.line_of_text(" ".join(lines), 9)

    section("Attendance in all classes")
    pdf.line_of_text(_attendance(report["attendance"]), 9)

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
