"""A family's receipt: one payment, or everything in a calendar year. Laid out so an employer can see who
paid, for whom, for which dates, and that it's settled. Only payments on bills paid in full get one."""

from datetime import date

from app.models.enums import PaymentMethod
from app.services.pdf_base import HEADINGS, LOGO, SchoolPDF
from app.services.tuition_pdf import METHODS, usd

# Used for the parts the Principal hasn't filled in under Front page.
SCHOOL_NAME = "Al Hidayah Academy"
SCHOOL_ADDRESS = "22011 SE 20th St, Sammamish, WA 98075"
SCHOOL_CONTACT = "(425) 394-8778\ncontact@alhidayahacademy.com"

NAVY, GOLD, MUTED, INK = (26, 36, 69), (217, 174, 60), (95, 95, 112), (17, 17, 24)
GREEN, GREEN_SOFT = (15, 122, 74), (221, 245, 232)
MARGIN = 18


def _day(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def _dates(start: date, end: date) -> str:
    first = f"{start:%b} {start.day}" + ("" if start.year == end.year else f", {start.year}")
    return f"{first} to {end:%b} {end.day}, {end.year}"


def receipt_number(payment: dict) -> str:
    return f"R-{payment['paid_on'].year}-{payment['id']:05d}"


class _Receipt(SchoolPDF):
    def text_at(self, x: float, w: float, text: str, size: float, color=INK, *, bold=False, align="L") -> None:
        self.set_x(x)
        self.set_font("DejaVu", style="B" if bold else "", size=size)
        self.set_text_color(*color)
        self.multi_cell(w, size * 0.52, text, align=align, new_x="LMARGIN", new_y="NEXT")

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("DejaVu", size=8)
        self.set_text_color(*MUTED)
        self.cell(0, 6, f"{self.title}  |  Page {self.page_no()} of {{nb}}", align="C")


def _header(pdf: _Receipt, heading: str, facts: list[tuple[str, str]]) -> None:
    pdf.set_fill_color(*NAVY)
    pdf.rect(0, 0, pdf.w, 5, style="F")
    pdf.set_fill_color(*GOLD)
    pdf.rect(0, 5, pdf.w, 1.2, style="F")
    logo = pdf.image(LOGO, x=MARGIN - 1, y=15, w=54, alt_text=SCHOOL_NAME)
    right = pdf.w / 2
    pdf.set_y(15)
    pdf.text_at(right, pdf.w - MARGIN - right, heading, 20, NAVY, bold=True, align="R")
    pdf.ln(2)
    for label, value in facts:
        pdf.text_at(right, pdf.w - MARGIN - right, f"{label}: {value}", 9.5, MUTED, align="R")
    pdf.set_y(max(pdf.get_y(), 15 + logo.rendered_height) + 8)


def _parties(pdf: _Receipt, payer: dict, school: dict) -> None:
    """The school on the left, who paid on the right."""
    half = (pdf.w - 2 * MARGIN - 10) / 2
    top, bottoms = pdf.get_y(), []
    paid_to = [SCHOOL_NAME, school["address"], school["contact"]]
    received = [payer["name"], payer["address"], payer["email"]]
    for x, title, lines in ((MARGIN, "PAID TO", paid_to), (MARGIN + half + 10, "RECEIVED FROM", received)):
        pdf.set_y(top)
        pdf.text_at(x, half, title, 8, MUTED, bold=True)
        pdf.ln(1.5)
        pdf.text_at(x, half, lines[0], 11.5, bold=True)
        pdf.ln(0.8)
        pdf.text_at(x, half, "\n".join(t for t in lines[1:] if t), 9.5)
        bottoms.append(pdf.get_y())
    pdf.set_y(max(bottoms) + 9)


def _amount(pdf: _Receipt, cents: int) -> None:
    """The total in a box. Receipts are only made for bills that are settled."""
    top, width = pdf.get_y(), pdf.w - 2 * MARGIN
    pdf.set_fill_color(246, 247, 252)
    pdf.rect(MARGIN, top, width, 24, style="F", round_corners=True, corner_radius=3)
    pdf.set_y(top + 4.5)
    pdf.text_at(MARGIN + 6, 90, "AMOUNT PAID", 8, MUTED, bold=True)
    pdf.ln(1)
    pdf.text_at(MARGIN + 6, 90, usd(cents), 20, NAVY, bold=True)
    pdf.set_fill_color(*GREEN_SOFT)
    pdf.rect(pdf.w - MARGIN - 48, top + 7, 42, 10, style="F", round_corners=True, corner_radius=5)
    pdf.set_xy(pdf.w - MARGIN - 48, top + 7)
    pdf.set_font("DejaVu", style="B", size=11)
    pdf.set_text_color(*GREEN)
    pdf.cell(42, 10, "PAID IN FULL", align="C")
    pdf.set_y(top + 32)


def _children(p: dict) -> str:
    names = p["child_names"]
    return names.replace(", ", "\n") if names else f"{p['children']} {'child' if p['children'] == 1 else 'children'}"


def _one(pdf: _Receipt, p: dict) -> None:
    rows = [
        ("For", f"Sunday School tuition, {p['label']}"),
        ("Dates covered", _dates(p["period_start"], p["period_end"])),
        ("Student" if p["children"] == 1 else "Students", _children(p)),
        ("Date paid", _day(p["paid_on"])),
        ("Paid by", METHODS[PaymentMethod(p["method"])]),
        ("Bill total", usd(p["billed_cents"])),
    ]
    pdf.set_draw_color(225)
    for label, value in rows:
        top = pdf.get_y()
        pdf.set_y(top + 2.4)
        pdf.text_at(MARGIN, 45, label, 10, MUTED)
        pdf.set_y(top + 2.4)
        pdf.text_at(MARGIN + 48, pdf.w - 2 * MARGIN - 48, value, 10, bold=label == "For")
        bottom = pdf.get_y() + 2.4
        pdf.line(MARGIN, bottom, pdf.w - MARGIN, bottom)
        pdf.set_y(bottom)


def _many(pdf: _Receipt, payments: list[dict]) -> None:
    pdf.set_font("DejaVu", size=8.5)
    pdf.set_text_color(*INK)
    pdf.set_draw_color(225)
    with pdf.table(
        col_widths=(25, 29, 62, 38, 17, 21),
        text_align=("LEFT", "LEFT", "LEFT", "LEFT", "LEFT", "RIGHT"),
        line_height=5,
        padding=1.6,
        borders_layout="HORIZONTAL_LINES",
        headings_style=HEADINGS,
    ) as table:
        table.row(("Date paid", "Receipt no.", "For", "Students", "Paid by", "Amount"))
        for p in payments:
            what = f"Tuition, {p['label']}\n{_dates(p['period_start'], p['period_end'])}"
            method, day = (
                METHODS[PaymentMethod(p["method"])],
                f"{p['paid_on']:%b} {p['paid_on'].day}, {p['paid_on'].year}",
            )
            table.row((day, receipt_number(p), what, _children(p), method, usd(p["amount_cents"])))


def render_receipt_pdf(payments: list[dict], payer: dict, school: dict, today: date, year: int | None = None) -> bytes:
    """`payer`: name, email, address. `school`: address, contact. With `year`, all payments go in one
    table; otherwise there's exactly one."""
    first = payments[0]
    title = f"Payments in {year}" if year else f"Receipt {receipt_number(first)}"
    pdf = _Receipt(title, blank=True)
    pdf.set_margins(MARGIN, 14)
    pdf.set_auto_page_break(True, margin=20)
    if year:
        facts = [("Payments", str(len(payments))), ("Prepared on", _day(today))]
        _header(pdf, f"Tuition receipt {year}", facts)
    else:
        _header(pdf, "Payment receipt", [("Receipt no.", receipt_number(first)), ("Prepared on", _day(today))])
    _parties(pdf, payer, school)
    total = sum(p["amount_cents"] for p in payments)
    _amount(pdf, total)
    if year:
        _many(pdf, payments)
    else:
        _one(pdf, first)
    pdf.ln(9)
    pdf.keep_together(12)
    width = pdf.w - 2 * MARGIN
    pdf.text_at(
        MARGIN, width, "Jazakum Allahu khairan. Thank you for supporting your child's learning.", 10.5, NAVY, bold=True
    )
    return bytes(pdf.output())
