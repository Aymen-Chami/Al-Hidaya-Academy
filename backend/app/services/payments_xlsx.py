"""The payment list as an Excel file: written with the school's children filled in, and read back when
it's uploaded. A row is one child; the bill can cover brothers and sisters too."""

import io
import re
from dataclasses import dataclass
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from app.core.errors import bad_request
from app.models.enums import PaymentMethod, TuitionPlan
from app.services.attendance_xlsx import open_workbook
from app.services.students_xlsx import _heading, _put, _text

COLUMNS = (
    ("Student", "name", 26),
    ("Parent account", None, 40),  # to recognize the family; not read back
    ("Father's name", "father", 24),
    ("Father's email", "father_email", 28),
    ("Mother's name", "mother", 24),
    ("Mother's email", "mother_email", 28),
    ("Plan", "plan", 12),
    ("For", "period", 34),
    ("Still owed on the bill", None, 21),
    ("Paid", "paid", 8),
    ("Amount", "amount", 12),
    ("Method", "method", 12),
    ("Date paid", "date", 14),
    ("Note", "note", 26),
    ("Student no.", "number", 12),
)
METHODS = {m.value: m for m in PaymentMethod} | {"cheque": PaymentMethod.CHECK, "credit card": PaymentMethod.CARD}
METHOD_WORDS = ("Cash", "Zelle", "Card", "Check", "PayPal", "Other")
MAX_ROWS = 2000

_HEADINGS = {heading.lower(): key for heading, key, _ in COLUMNS if key} | {
    "student name": "name",
    "student's name": "name",
    "name of student": "name",
    "child": "name",
    "child's name": "name",
    "student's first name": "first",
    "student first name": "first",
    "first name": "first",
    "student's last name": "last",
    "student last name": "last",
    "last name": "last",
    "father": "father",
    "father name": "father",
    "father's full name": "father",
    "father's email address": "father_email",
    "mother": "mother",
    "mother name": "mother",
    "mother's full name": "mother",
    "mother's email address": "mother_email",
    "payment plan": "plan",
    "monthly or quarterly": "plan",
    "monthly/quarterly": "plan",
    "month": "period",
    "period": "period",
    "for which month": "period",
    "payment made": "paid",
    "amount paid": "amount",
    "payment amount": "amount",
    "payment method": "method",
    "method of payment": "method",
    "date": "date",
    "payment date": "date",
}


@dataclass
class PaymentRow:
    row: int  # as Excel numbers it
    name: str
    number: int | None
    father: str
    mother: str
    father_email: str | None
    mother_email: str | None
    plan: TuitionPlan | None
    period: date | str | None  # a day in it, or the name of the bill
    paid: bool | None  # None = the cell is empty
    amount_cents: int | None  # None = everything that's still owed
    method: PaymentMethod | None
    paid_on: date | None
    note: str
    problem: str | None  # something on the row can't be read


# ---------------------------------------------------------------- writing


def render_payments_xlsx(rows: list[dict]) -> bytes:
    book = Workbook()
    ws = book.active
    ws.title = "Payments"
    for i, (heading, _, width) in enumerate(COLUMNS, start=1):
        _put(ws, 1, i, heading)
        ws.column_dimensions[get_column_letter(i)].width = width
    _heading(ws, 1, len(COLUMNS))
    ws.freeze_panes = "B2"
    for n, row in enumerate(rows, start=2):
        for i, (heading, _, _) in enumerate(COLUMNS, start=1):
            _put(ws, n, i, row.get(heading))
    last = max(len(rows) + 200, 300)
    choices = {"Plan": "Monthly,Quarterly", "Paid": "Yes,No", "Method": ",".join(METHOD_WORDS)}
    for i, (heading, _, _) in enumerate(COLUMNS, start=1):
        letter = get_column_letter(i)
        if heading in choices:
            rule = DataValidation(type="list", formula1=f'"{choices[heading]}"', allow_blank=True)
            ws.add_data_validation(rule)
            rule.add(f"{letter}2:{letter}{last}")
        for n in range(2, last + 1):
            if heading in ("Amount", "Still owed on the bill"):
                ws[f"{letter}{n}"].number_format = '"$"#,##0.00'
            elif heading == "Date paid":
                ws[f"{letter}{n}"].number_format = "mm/dd/yyyy"
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


# ---------------------------------------------------------------- reading


def _header(value) -> str:
    text = _text(value).lower().replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    return re.sub(r"\s*(\(.*\))?\s*[?:*]*\s*$", "", text)


def _day(value) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for form in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(_text(value), form).date()
        except ValueError:
            continue
    return None


def _month(text: str) -> date | None:
    for form in ("%B %Y", "%b %Y", "%m/%Y", "%Y-%m"):
        try:
            return datetime.strptime(text, form).date()
        except ValueError:
            continue
    return None


def _email(value) -> str | None:
    text = _text(value).lower()
    return text if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text) and len(text) <= 254 else None


def _cents(value) -> int | None:
    """None when it isn't an amount."""
    if isinstance(value, (int, float)):
        cents = round(value * 100)
    else:
        clean = re.sub(r"[$,\s]", "", _text(value))
        if not re.fullmatch(r"\d+(\.\d{1,2})?", clean):
            return None
        cents = round(float(clean) * 100)
    return cents if 0 < cents <= 10_000_000 else None


def _read_row(n: int, cell) -> PaymentRow | None:
    name = _text(cell("name")) or f"{_text(cell('first'))} {_text(cell('last'))}".strip()
    if not name:
        return None
    problems = []

    paid_text = _text(cell("paid")).lower()
    paid = {"yes": True, "y": True, "true": True, "paid": True, "no": False, "n": False, "false": False}.get(paid_text)
    if paid is None and paid_text == "not paid":
        paid = False
    elif paid is None and paid_text:
        problems.append(f'Paid says "{paid_text[:30]}". Use Yes or No.')

    plan_text = _text(cell("plan")).lower()
    plan = TuitionPlan(plan_text) if plan_text in ("monthly", "quarterly") else None
    if plan_text and plan is None:
        problems.append(f'Plan says "{plan_text[:30]}". Use Monthly or Quarterly.')

    amount = _cents(cell("amount"))
    if paid and _text(cell("amount")) and amount is None:
        problems.append("The amount can't be read.")
    paid_on = _day(cell("date"))
    if paid and _text(cell("date")) and paid_on is None:
        problems.append("The date can't be read. Use a date such as 01/05/2027.")

    # A method the app doesn't have, such as Venmo, is kept in the note.
    note, method_text = _text(cell("note")), _text(cell("method"))
    method = METHODS.get(method_text.lower())
    if method_text and method is None:
        method = PaymentMethod.OTHER
        note = f"{method_text}. {note}".strip()

    period = cell("period")
    period_text = _text(period)
    number = _text(cell("number"))
    return PaymentRow(
        row=n,
        name=name[:160],
        number=int(number) if number.isdecimal() and len(number) < 10 else None,
        father=_text(cell("father"))[:160],
        mother=_text(cell("mother"))[:160],
        father_email=_email(cell("father_email")),
        mother_email=_email(cell("mother_email")),
        plan=plan,
        period=_day(period) or _month(period_text) or period_text or None,
        paid=paid,
        amount_cents=amount,
        method=method,
        paid_on=paid_on,
        note=note[:200],
        problem=" ".join(problems) or None,
    )


def read_payments(content: bytes) -> list[PaymentRow]:
    for ws in open_workbook(content).worksheets:
        columns: dict[str, int] = {}
        rows: list[PaymentRow] = []
        for n, cells in enumerate(ws.iter_rows(max_row=min(ws.max_row, MAX_ROWS), max_col=60, values_only=True), 1):
            if not columns:
                found: dict[str, int] = {}
                for i, v in enumerate(cells):
                    if key := _HEADINGS.get(_header(v)):
                        found.setdefault(key, i)
                if "paid" in found and ("name" in found or {"first", "last"} <= found.keys()):
                    columns = found
                elif n >= 10:
                    break
                continue
            if ws.row_dimensions[n].hidden:
                continue

            def cell(key: str, *, cells=cells, columns=columns):
                return cells[columns[key]] if key in columns else None

            if row := _read_row(n, cell):
                rows.append(row)
        if rows:
            return rows
    raise bad_request(
        "NOTHING_TO_IMPORT",
        "No payments were found. The list needs a heading row with at least Student and Paid. Download the list "
        "from this page to start from.",
    )
