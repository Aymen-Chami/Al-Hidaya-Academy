"""Tuition. The Principal sets the fees and records payments; each family sees its own."""

import asyncio
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response, status
from sqlalchemy import select

from app.api.deps import CurrentUser, PrincipalUser, SessionDep, actor
from app.api.uploads import read_upload
from app.core import clock
from app.core.errors import DomainError, not_found
from app.core.school_year import Span, month_of, quarter_of
from app.models import school_info_t
from app.schemas.communication import CreatedOut
from app.schemas.tuition import (
    AmountIn,
    BilledFamiliesOut,
    MyPaymentsOut,
    NoticeIn,
    PaymentImportOut,
    PaymentIn,
    PlanIn,
    ReceiptAddressIn,
    SettingsEffectOut,
    TuitionReportOut,
    TuitionSettingsIn,
    TuitionSettingsOut,
)
from app.services.engine import payment_import
from app.services.engine import tuition as engine
from app.services.engine.tx import engine_tx
from app.services.payments_xlsx import read_payments, render_payments_xlsx
from app.services.queries import tuition
from app.services.receipt_pdf import SCHOOL_ADDRESS, SCHOOL_CONTACT, render_receipt_pdf
from app.services.tuition_pdf import render_tuition_pdf

router = APIRouter(tags=["tuition"])

By = Annotated[Literal["month", "quarter"], Query(description="Report on the month or the quarter")]
Containing = Annotated[date | None, Query(description="Any day in that month or quarter; default today")]


class _OnlyLookingError(Exception):
    """Undoes the transaction of a preview."""


def _span(by: str, day: date | None) -> Span:
    day = day or clock.school_today()
    return month_of(day) if by == "month" else quarter_of(day)


@router.get("/me/payments")
async def my_payments(user: CurrentUser, session: SessionDep) -> MyPaymentsOut:
    s = await tuition.settings(session)
    charges = await tuition.family_charges(session, user.id)
    address = await tuition.receipt_address(session, user.id)
    return MyPaymentsOut.model_validate(
        {"instructions": s["instructions"] if s else "", "charges": charges, "receipt_address": address}
    )


@router.put("/me/payments/{charge_id}/notice", status_code=status.HTTP_204_NO_CONTENT)
async def say_paid(charge_id: int, body: NoticeIn, user: CurrentUser) -> None:
    """Tells the Principal a payment was sent. Reminders wait while it's being checked."""
    async with engine_tx() as tx:
        await engine.notify_paid(tx, actor(user), charge_id, body.model_dump())


@router.delete("/me/payments/{charge_id}/notice", status_code=status.HTTP_204_NO_CONTENT)
async def withdraw_paid(charge_id: int, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await engine.withdraw_notice(tx, actor(user), charge_id)


@router.put("/me/receipt-address", status_code=status.HTTP_204_NO_CONTENT)
async def save_receipt_address(body: ReceiptAddressIn, user: CurrentUser) -> None:
    """The home address printed on this parent's receipts; empty removes it."""
    async with engine_tx() as tx:
        await engine.save_receipt_address(tx, actor(user), body.address)


@router.get("/me/receipts.pdf")
async def my_receipt(
    user: CurrentUser,
    session: SessionDep,
    payment_id: int | None = None,
    year: Annotated[int | None, Query(ge=2000, le=2100)] = None,
) -> Response:
    """A receipt for one payment, or for everything paid in a calendar year (default: this one). Only for
    bills that are paid in full."""
    year = year or clock.school_today().year
    paid = await tuition.family_payments(session, user.id)
    mine = [p for p in paid if (p["id"] == payment_id if payment_id else p["paid_on"].year == year)]
    if not mine:
        raise not_found("Payment")
    mine = [p for p in mine if p["paid_cents"] >= p["billed_cents"]]
    if not mine:
        raise DomainError("NOT_PAID_IN_FULL", "The receipt is ready once the bill is paid in full.")
    info = (await session.execute(select(school_info_t))).mappings().first() or {}
    school = {
        "address": info.get("address") or SCHOOL_ADDRESS,
        "contact": info.get("contact") or SCHOOL_CONTACT,
    }
    payer = {
        "name": f"{user.first_name} {user.last_name}",
        "email": user.email,
        "address": await tuition.receipt_address(session, user.id),
    }
    today = clock.school_today()
    await session.commit()
    pdf = await asyncio.to_thread(render_receipt_pdf, mine, payer, school, today, None if payment_id else year)
    filename = f"receipt-{payment_id}.pdf" if payment_id else f"payments-{year}.pdf"
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.post("/tuition/notices/{notice_id}/confirm", status_code=status.HTTP_201_CREATED)
async def confirm_notice(notice_id: int, user: PrincipalUser) -> CreatedOut:
    """The money arrived: records the payment as the parent described it."""
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.confirm_notice(tx, actor(user), notice_id))


@router.post("/tuition/notices/{notice_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
async def reject_notice(notice_id: int, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await engine.reject_notice(tx, actor(user), notice_id)


@router.get("/tuition/settings")
async def get_tuition_settings(user: PrincipalUser, session: SessionDep) -> TuitionSettingsOut | None:
    s = await tuition.settings(session)
    return TuitionSettingsOut.model_validate(s) if s else None


@router.put("/tuition/settings", status_code=status.HTTP_204_NO_CONTENT)
async def save_tuition_settings(body: TuitionSettingsIn, user: PrincipalUser) -> None:
    """Saves the fees and brings unpaid current charges up to date with them."""
    async with engine_tx() as tx:
        await engine.save_settings(tx, actor(user), body.model_dump())


@router.post("/tuition/settings/preview")
async def preview_tuition_settings(body: TuitionSettingsIn, user: PrincipalUser) -> SettingsEffectOut:
    """What saving these fees would do to the bills. It's saved and undone, so the numbers are exact."""
    effect: dict = {}
    try:
        async with engine_tx() as tx:
            effect = await engine.settings_effect(tx, actor(user), body.model_dump())
            raise _OnlyLookingError
    except _OnlyLookingError:
        pass
    return SettingsEffectOut.model_validate(effect)


@router.get("/tuition/families")
async def list_billed_families(user: PrincipalUser, session: SessionDep) -> BilledFamiliesOut:
    return BilledFamiliesOut.model_validate(await tuition.families(session))


@router.put("/tuition/students/{student_id}/plan", status_code=status.HTTP_204_NO_CONTENT)
async def set_student_plan(student_id: int, body: PlanIn, user: PrincipalUser) -> None:
    """Whether this child is paid for by the month or by the quarter."""
    async with engine_tx() as tx:
        await engine.set_student_plan(tx, actor(user), student_id, body.plan)


@router.get("/tuition/report")
async def tuition_report(
    user: PrincipalUser, session: SessionDep, by: By = "month", day: Containing = None
) -> TuitionReportOut:
    """Who paid and who hasn't, for one month or quarter."""
    span = _span(by, day)
    report = await tuition.report(session, span.start, span.end)
    configured = await tuition.settings(session) is not None
    return TuitionReportOut.model_validate({**report, "label": span.label, "configured": configured})


@router.get("/tuition/report.pdf")
async def tuition_report_pdf(
    user: PrincipalUser, session: SessionDep, by: By = "month", day: Containing = None
) -> Response:
    span = _span(by, day)
    report = await tuition.report(session, span.start, span.end)
    await session.commit()
    pdf = await asyncio.to_thread(render_tuition_pdf, report, span.label)
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="tuition-{by}-{span.start}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.patch("/tuition/charges/{charge_id}", status_code=status.HTTP_204_NO_CONTENT)
async def change_amount(charge_id: int, body: AmountIn, user: PrincipalUser) -> None:
    """Changes what this family owes for this period; 0 waives it."""
    async with engine_tx() as tx:
        await engine.set_amount(tx, actor(user), charge_id, body.amount_cents)


@router.post("/tuition/charges/{charge_id}/payments", status_code=status.HTTP_201_CREATED)
async def record_payment(charge_id: int, body: PaymentIn, user: PrincipalUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.record_payment(tx, actor(user), charge_id, body.model_dump()))


@router.delete("/tuition/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_payment(payment_id: int, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await engine.remove_payment(tx, actor(user), payment_id)


# ---------------------------------------------------------------- payments from Excel


@router.get("/tuition/payments.xlsx")
async def payment_list(user: PrincipalUser, session: SessionDep, day: Containing = None) -> Response:
    """The approved children with their family's bill for that month, to fill in and upload."""
    day = day or clock.school_today()
    rows = await tuition.payment_list(session, day)
    await session.commit()
    return Response(
        await asyncio.to_thread(render_payments_xlsx, rows),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="payments-{day:%Y-%m}.xlsx"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/tuition/import")
async def import_payment_list(
    request: Request, user: PrincipalUser, day: Containing = None, save: bool = False
) -> PaymentImportOut:
    """Send the .xlsx file as the request body. Without `save` the import runs and is undone, so what's
    shown is exactly what saving would do."""
    rows = await asyncio.to_thread(read_payments, await read_upload(request))
    result: dict = {}
    try:
        async with engine_tx() as tx:
            result = await payment_import.import_payments(tx, actor(user), rows, day or clock.school_today())
            if not save:
                raise _OnlyLookingError
    except _OnlyLookingError:
        pass
    return PaymentImportOut.model_validate({**result, "saved": save})
