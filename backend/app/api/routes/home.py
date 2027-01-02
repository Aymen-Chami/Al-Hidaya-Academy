"""The week at home (parents), thanks (teachers), and the value of the week (the Principal)."""

from datetime import date

from fastapi import APIRouter, status

from app.api.deps import CanTeachUser, CurrentUser, PrincipalUser, SessionDep, actor
from app.core import clock
from app.schemas.community import FamilyWeekOut, HomeStarIn, ThanksOut, ValueWeekIn, ValueWeekOut
from app.schemas.progress import GrowthValue
from app.services.engine import home as engine
from app.services.engine.tx import engine_tx
from app.services.queries import home
from app.services.queries.progress import sunday_of

router = APIRouter(tags=["home"])


@router.get("/me/week")
async def my_week(user: CurrentUser, session: SessionDep) -> FamilyWeekOut:
    return FamilyWeekOut.model_validate(await home.family_week(session, user.id))


@router.put("/me/home-stars/{student_id}/{value}", status_code=status.HTTP_204_NO_CONTENT)
async def set_home_star(student_id: int, value: GrowthValue, body: HomeStarIn, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await engine.set_home_star(tx, actor(user), student_id, value, body.given)


@router.put("/me/thanks/{teacher_id}", status_code=status.HTTP_204_NO_CONTENT)
async def thank(teacher_id: int, user: CurrentUser) -> None:
    async with engine_tx() as tx:
        await engine.thank(tx, actor(user), teacher_id)


@router.get("/me/thanks")
async def my_thanks(user: CanTeachUser, session: SessionDep) -> list[ThanksOut]:
    return [ThanksOut.model_validate(t) for t in await home.my_thanks(session, user.id)]


@router.get("/value-weeks")
async def value_weeks(_: CanTeachUser, session: SessionDep) -> list[ValueWeekOut]:
    """This week's value and the next ones."""
    weeks = await home.value_weeks(session, sunday_of(clock.school_today()), home.WEEKS_AHEAD)
    return [ValueWeekOut.model_validate(w) for w in weeks]


@router.put("/value-weeks/{sunday}", status_code=status.HTTP_204_NO_CONTENT)
async def set_value(sunday: date, body: ValueWeekIn, user: PrincipalUser) -> None:
    async with engine_tx() as tx:
        await engine.set_value(tx, actor(user), sunday, body.value, body.note or None)
