"""Tuition. The Principal and the Treasurer see and record payments; only the Principal sets fees or
changes what a family owes. Each family sees its own."""

import asyncio
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, PrincipalUser, SessionDep, TuitionUser, actor
from app.core import clock
from app.core.school_year import Span, month_of, quarter_of
from app.schemas.communication import CreatedOut
from app.schemas.tuition import (
    AmountIn,
    BilledFamiliesOut,
    MyPaymentsOut,
    PaymentIn,
    PlanIn,
    TuitionReportOut,
    TuitionSettingsIn,
    TuitionSettingsOut,
)
from app.services.engine import tuition as engine
from app.services.engine.tx import engine_tx
from app.services.queries import tuition
from app.services.tuition_pdf import render_tuition_pdf

router = APIRouter(tags=["tuition"])

By = Annotated[Literal["month", "quarter"], Query(description="Report on the month or the quarter")]
Containing = Annotated[date | None, Query(description="Any day in that month or quarter; default today")]


def _span(by: str, day: date | None) -> Span:
    day = day or clock.school_today()
    return month_of(day) if by == "month" else quarter_of(day)


@router.get("/me/payments")
async def my_payments(user: CurrentUser, session: SessionDep) -> MyPaymentsOut:
    s = await tuition.settings(session)
    charges = await tuition.family_charges(session, user.id)
    return MyPaymentsOut.model_validate({"instructions": s["instructions"] if s else "", "charges": charges})


@router.get("/tuition/settings")
async def get_tuition_settings(user: PrincipalUser, session: SessionDep) -> TuitionSettingsOut | None:
    s = await tuition.settings(session)
    return TuitionSettingsOut.model_validate(s) if s else None


@router.put("/tuition/settings", status_code=status.HTTP_204_NO_CONTENT)
async def save_tuition_settings(body: TuitionSettingsIn, user: PrincipalUser) -> None:
    """Saves the fees and brings unpaid current charges up to date with them."""
    async with engine_tx() as tx:
        await engine.save_settings(tx, actor(user), body.model_dump())


@router.get("/tuition/families")
async def list_billed_families(user: TuitionUser, session: SessionDep) -> BilledFamiliesOut:
    return BilledFamiliesOut.model_validate(await tuition.families(session))


@router.put("/tuition/families/{family_id}/plan", status_code=status.HTTP_204_NO_CONTENT)
async def set_family_plan(family_id: int, body: PlanIn, user: TuitionUser) -> None:
    async with engine_tx() as tx:
        await engine.set_plan(tx, actor(user), family_id, body.plan)


@router.get("/tuition/report")
async def tuition_report(
    user: TuitionUser, session: SessionDep, by: By = "month", day: Containing = None
) -> TuitionReportOut:
    """Who paid and who hasn't, for one month or quarter."""
    span = _span(by, day)
    report = await tuition.report(session, span.start, span.end)
    configured = await tuition.settings(session) is not None
    return TuitionReportOut.model_validate({**report, "label": span.label, "configured": configured})


@router.get("/tuition/report.pdf")
async def tuition_report_pdf(
    user: TuitionUser, session: SessionDep, by: By = "month", day: Containing = None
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
async def record_payment(charge_id: int, body: PaymentIn, user: TuitionUser) -> CreatedOut:
    async with engine_tx() as tx:
        return CreatedOut(id=await engine.record_payment(tx, actor(user), charge_id, body.model_dump()))


@router.delete("/tuition/payments/{payment_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_payment(payment_id: int, user: TuitionUser) -> None:
    async with engine_tx() as tx:
        await engine.remove_payment(tx, actor(user), payment_id)
