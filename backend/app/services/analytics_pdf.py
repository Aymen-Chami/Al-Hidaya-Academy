"""The Reports page as a PDF, for a meeting: numbers only, no children's or parents' names."""

from datetime import date

from app.services.pdf_base import HEADINGS, SchoolPDF
from app.services.student_pdf import LEVELS


def _usd(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def _percent(n: int | None) -> str:
    return "–" if n is None else f"{n}%"


def render_analytics_pdf(d: dict, today: date) -> bytes:
    pdf = SchoolPDF("School report")
    pdf.line_of_text("School report", 18, bold=True)
    pdf.line_of_text(f"{today:%B} {today.day}, {today.year}", 10, gray=90)

    def section(title: str, note: str, headings: tuple[str, ...], widths: tuple[int, ...], rows: list, empty: str):
        pdf.ln(6)
        pdf.keep_together(36)
        pdf.line_of_text(title, 12, bold=True)
        pdf.line_of_text(note if rows else empty, 9, gray=90)
        if not rows:
            return
        pdf.ln(1.5)
        pdf.set_font("DejaVu", size=8.5)
        pdf.set_text_color(20)
        align = ("LEFT", *["LEFT" if w > 30 else "CENTER" for w in widths[1:]])
        with pdf.table(
            col_widths=widths, text_align=align, line_height=4.8, padding=1.2, headings_style=HEADINGS
        ) as table:
            for cells in (headings, *rows):
                table.row([str(c) for c in cells])

    def who(c: dict) -> str:
        return ", ".join(v for v in (c["period"].label, c["teacher"]) if v)

    section(
        "Students and seats",
        "Children with a seat in each class.",
        ("Class", "Period and teacher", "Students", "Seats", "Waiting"),
        (65, 65, 22, 22, 22),
        [(c["name"], who(c), c["students"], c["capacity"], c["waitlist"]) for c in d["seats"]],
        "No classes yet.",
    )
    section(
        "Enrollment",
        "Children approved in at least one class.",
        ("Month", "Joined", "Left", "Total", "A year before"),
        (70, 28, 28, 28, 30),
        [
            (
                f"{m['month']:%B %Y}",
                m["joined"],
                m["left"],
                m["total"],
                "–" if m["last_year"] is None else m["last_year"],
            )
            for m in d["enrollment"]
        ],
        "Nothing recorded yet.",
    )
    a = d["attendance"]
    compared = [
        *((p["period"].label + ", all classes", "", p) for p in a["periods"]),
        *((c["name"], who(c), c) for c in a["classes"]),
    ]
    section(
        "Attendance by period and class",
        f"{a['label']}"
        + (f", next to the {a['last_label'][0].lower()}{a['last_label'][1:]}." if a["last_label"] else "."),
        ("Class", "Period and teacher", "This quarter", "Last quarter", "School days"),
        (62, 62, 24, 24, 24),
        [(name, teacher, _percent(r["rate"]), _percent(r["last_rate"]), r["days"]) for name, teacher, r in compared],
        "No attendance yet.",
    )
    section(
        "Learning",
        "How many students are at each level now.",
        ("Class", "Working on", *LEVELS.values(), "Not set"),
        (42, 46, 21, 23, 21, 21, 21),
        [(k["name"], k["skill"], *k["counts"], len(k["unset"])) for k in d["learning"]],
        "Appears once teachers add what their classes work on.",
    )
    cards = d["report_cards"]
    section(
        "Report cards",
        f"{cards['label']}: students with every level set, and with a comment from the quarter.",
        ("Class", "Period and teacher", "Levels", "Comments"),
        (65, 65, 30, 30),
        [
            (
                c["name"],
                who(c),
                f"{c['students'] - len(c['missing_levels'])} of {c['students']}" if c["skills"] else "No skills yet",
                f"{c['students'] - len(c['missing_comments'])} of {c['students']}",
            )
            for c in cards["classes"]
        ],
        "No students in classes yet.",
    )
    if t := d["tuition"]:
        paid = "No bill has come due yet."
        if t["due_bills"]:
            paid = f"Paid on time this school year: {round(100 * t['paid_on_time'] / t['due_bills'])}% of bills."
        section(
            "Tuition ahead",
            f"{paid} Family discounts: {_usd(t['discount_cents'])}. Children free now: {t['free_children']}.",
            ("Due in", "Monthly", "Quarterly", "Total", "Paid already"),
            (60, 30, 30, 30, 30),
            [
                (
                    f"{m['month']:%B %Y}",
                    _usd(m["monthly_cents"]),
                    _usd(m["quarterly_cents"]),
                    _usd(m["monthly_cents"] + m["quarterly_cents"]),
                    _usd(m["paid_cents"]),
                )
                for m in t["months"]
            ],
            "",
        )
    fam = d["families"]
    rows = [
        ("Parent accounts", fam["parents"]),
        ("Invited, not signed up yet", len(fam["not_signed_up"])),
        ("Signed up, no child added", len(fam["no_child"])),
        ("Children in no class", len(fam["no_class"])),
        ("Children without a parent account", len(fam["no_account"])),
        *((f"Feedback: {x['topic']}", f"{x['count']} ({x['waiting']} not answered)") for x in fam["feedback"] or []),
    ]
    section("Families", "How families are set up in the app.", ("", "Count"), (120, 60), rows, "")
    return bytes(pdf.output())
