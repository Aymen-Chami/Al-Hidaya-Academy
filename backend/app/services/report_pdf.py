"""Renders the enrollment report (services/queries/report.py) as a PDF."""

from datetime import datetime
from pathlib import Path

from fpdf import FPDF
from fpdf.enums import TableCellFillMode
from fpdf.fonts import FontFace

from app.models.enums import AttendanceStatus, Period

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
COLUMNS = ("Student", "Status", "Family contact", "On time", "Tardy", "Absent", "Other")
WIDTHS = (50, 24, 70, 14, 14, 14, 14)


class _Report(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("DejaVu", size=8)
        self.set_text_color(110)
        self.cell(0, 6, f"Page {self.page_no()} of {{nb}}", align="C")


def report_filename(now: datetime) -> str:
    return f"al-hidayah-enrollment-{now:%Y-%m-%d}.pdf"


def _name(person: dict) -> str:
    return f"{person['first_name']} {person['last_name']}"


def _contact(family: dict | None) -> str:
    if family is None:
        return "No family account"
    return "\n".join(v for v in (_name(family), family["email"], family["phone"]) if v)


def _rows(cls: dict, attendance: dict) -> list[tuple[str, ...]]:
    def row(student_id: int, name: str, status: str, contact: str) -> tuple[str, ...]:
        marks = attendance.get((cls["id"], student_id), {})
        return (name, status, contact, *(str(marks.get(s, 0)) for s in AttendanceStatus))

    rows = [row(s["student_id"], _name(s), s["status"].capitalize(), _contact(s["family"])) for s in cls["roster"]]
    rows += [
        row(w["student_id"], _name(w), f"Waitlist #{w['position']}", _contact(w["family"])) for w in cls["waitlist"]
    ]
    seen = {s["student_id"] for s in (*cls["roster"], *cls["waitlist"])}
    for e in cls["rejected"]:
        if e["student"]["id"] not in seen:
            rows.append(row(e["student"]["id"], _name(e["student"]), "Not approved", _contact(e["family"])))
            seen.add(e["student"]["id"])
    rows += [row(s["student_id"], _name(s), "Left class", "") for s in cls["left"] if s["student_id"] not in seen]
    return rows


def render_enrollment_pdf(report: dict, now: datetime) -> bytes:
    pdf = _Report(format="Letter")
    pdf.add_font("DejaVu", fname=FONTS / "DejaVuSans.ttf")
    pdf.add_font("DejaVu", style="B", fname=FONTS / "DejaVuSans-Bold.ttf")
    pdf.set_text_shaping(True)  # joins and orders Arabic text correctly
    pdf.set_margins(8, 12)
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_title("Al Hidayah Academy enrollment")
    pdf.add_page()

    def line(text: str, size: int, *, bold: bool = False, gray: int = 20) -> None:
        pdf.set_font("DejaVu", style="B" if bold else "", size=size)
        pdf.set_text_color(gray)
        pdf.multi_cell(0, size * 0.52, text, new_x="LMARGIN", new_y="NEXT")

    def table(headings: tuple[str, ...], widths: tuple[int, ...], rows: list[tuple[str, ...]]) -> None:
        pdf.set_font("DejaVu", size=8)
        pdf.set_text_color(20)
        pdf.set_draw_color(205)
        with pdf.table(
            col_widths=widths,
            align="LEFT",
            text_align=("LEFT", "LEFT", "LEFT", *["CENTER"] * 4)[: len(widths)],
            line_height=4.2,
            padding=1,
            headings_style=FontFace(emphasis="BOLD", fill_color=(230, 233, 252)),
            cell_fill_color=(248, 248, 251),
            cell_fill_mode=TableCellFillMode.ROWS,
        ) as t:
            for cells in (headings, *rows):
                t.row(cells)

    line("Al Hidayah Academy", 18, bold=True)
    line("Sunday School enrollment", 12)
    line(
        f"Saved {now:%B %d, %Y} (UTC). {report['student_count']} students enrolled, "
        f"{report['enrollment_count']} class places, {len(report['classes'])} classes.",
        9,
        gray=90,
    )
    for cls in report["classes"]:
        pdf.ln(5)
        if pdf.will_page_break(40):
            pdf.add_page()
        line(cls["name"], 12, bold=True)
        teacher = cls["teacher"]["label"] if cls["teacher"] else "No teacher"
        line(
            f"{Period(cls['period']).label}  |  {teacher}  |  {cls['seats_taken']} of {cls['capacity']} seats taken"
            + ("" if cls["published"] else "  |  Draft"),
            9,
            gray=90,
        )
        pdf.ln(1.5)
        rows = _rows(cls, report["attendance"])
        if rows:
            table(COLUMNS, WIDTHS, rows)
        else:
            line("No students.", 9, gray=90)
    if report["unplaced"]:
        pdf.ln(6)
        if pdf.will_page_break(40):
            pdf.add_page()
        line("Children on file with no class", 12, bold=True)
        pdf.ln(1.5)
        table(("Student", "Family email"), (80, 120), [(_name(s), s["email"] or "") for s in report["unplaced"]])
    return bytes(pdf.output())
