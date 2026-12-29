"""A family's payment receipt: one payment, or everything in a calendar year."""

from datetime import date

from app.services.pdf_base import HEADINGS, SchoolPDF
from app.services.tuition_pdf import METHODS, usd


def _day(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def render_receipt_pdf(
    title: str, name: str, email: str, payments: list[dict], school: list[str], today: date
) -> bytes:
    pdf = SchoolPDF(title)
    pdf.line_of_text("Al Hidayah Academy Sunday School", 11, gray=90)
    for line in school:
        pdf.line_of_text(line, 9, gray=90)
    pdf.ln(4)
    pdf.line_of_text(title, 18, bold=True)
    pdf.ln(2)
    pdf.line_of_text(f"Received from {name} ({email})", 11)
    pdf.ln(4)
    pdf.set_font("DejaVu", size=10)
    pdf.set_text_color(20)
    with pdf.table(
        col_widths=(48, 78, 36, 34),
        text_align=("LEFT", "LEFT", "LEFT", "RIGHT"),
        line_height=6,
        padding=1.5,
        headings_style=HEADINGS,
    ) as table:
        table.row(("Date", "For", "Paid by", "Amount"))
        for p in payments:
            table.row((_day(p["paid_on"]), f"Tuition, {p['label']}", METHODS[p["method"]], usd(p["amount_cents"])))
    pdf.ln(4)
    pdf.line_of_text(f"Total: {usd(sum(p['amount_cents'] for p in payments))}", 13, bold=True)
    pdf.ln(6)
    pdf.line_of_text(f"These are tuition payments, not donations. Prepared on {_day(today)}.", 9, gray=90)
    return bytes(pdf.output())
