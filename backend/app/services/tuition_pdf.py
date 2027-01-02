"""The paid / not paid report as a PDF."""

from app.models.enums import PaymentMethod, TuitionPlan
from app.services.pdf_base import HEADINGS, SchoolPDF

METHODS = {
    PaymentMethod.CASH: "Cash",
    PaymentMethod.ZELLE: "Zelle",
    PaymentMethod.PAYPAL: "PayPal",
    PaymentMethod.CARD: "Card",
    PaymentMethod.CHECK: "Check",
    PaymentMethod.OTHER: "Other",
}
PLANS = {TuitionPlan.MONTHLY: "Monthly", TuitionPlan.QUARTERLY: "Quarterly"}
SETTLED = ("paid", "waived")


def usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def render_tuition_pdf(report: dict, title: str) -> bytes:
    pdf = SchoolPDF(f"Tuition: {title}", landscape=True)
    pdf.line_of_text("Tuition report", 11, gray=90)
    pdf.line_of_text(title, 18, bold=True)
    pdf.line_of_text(
        f"Billed {usd(report['billed_cents'])}.  Paid {usd(report['paid_cents'])}.  "
        f"Still owed {usd(report['balance_cents'])}.",
        10,
    )
    if report["by_method"]:
        parts = [f"{METHODS[m]} {usd(c)}" for m, c in report["by_method"].items()]
        pdf.line_of_text("Paid by: " + ", ".join(parts), 9, gray=90)

    groups = (
        ("Not paid in full", [c for c in report["charges"] if c["status"] not in SETTLED]),
        ("Paid", [c for c in report["charges"] if c["status"] in SETTLED]),
    )
    for heading, charges in groups:
        pdf.ln(5)
        pdf.keep_together(35)
        pdf.line_of_text(f"{heading} ({len(charges)})", 12, bold=True)
        pdf.ln(1.5)
        if not charges:
            pdf.line_of_text("None.", 9, gray=90)
            continue
        pdf.set_font("DejaVu", size=8)
        pdf.set_text_color(20)
        with pdf.table(
            col_widths=(38, 50, 36, 34, 17, 18, 18, 18, 34),
            text_align=("LEFT", "LEFT", "LEFT", "LEFT", "LEFT", "RIGHT", "RIGHT", "RIGHT", "LEFT"),
            line_height=4.4,
            padding=1,
            headings_style=HEADINGS,
        ) as table:
            table.row(("Family", "Contact", "For", "Children", "Status", "Billed", "Paid", "Owed", "Payments"))
            for c in charges:
                f = c["family"]
                table.row(
                    (
                        f"{f['last_name']}, {f['first_name']}",
                        "\n".join(v for v in (f["email"], f["phone"]) if v),
                        f"{c['label']}\n{PLANS[c['plan']]}",
                        c["child_names"] or str(c["children"]),
                        c["status"].capitalize(),
                        usd(c["amount_cents"]),
                        usd(c["paid_cents"]),
                        usd(c["balance_cents"]),
                        "\n".join(
                            f"{p['paid_on'].month}/{p['paid_on'].day} {METHODS[p['method']]}"
                            + (f" {usd(p['amount_cents'])}" if len(c["payments"]) > 1 else "")
                            for p in c["payments"]
                        ),
                    )
                )
    return bytes(pdf.output())
