"""/api/v1/forecast (M4): monthly forecasts and the daily cash-flow projection."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import error_responses
from app.schemas.forecast import CashflowResponse, ForecastResponse
from app.services import forecast as svc

router = APIRouter(prefix="/forecast", tags=["forecast"])


@router.get("", response_model=ForecastResponse, responses=error_responses(401, 422, 503))
def forecast(
    user: CurrentUser, db: DbSession, months: Annotated[int, Query(ge=1, le=3)] = 3
) -> ForecastResponse:
    """Forecasts for the next 1-3 calendar months, with confidence and measured accuracy."""
    return svc.forecast(db, user.id, months)


@router.get("/cashflow", response_model=CashflowResponse, responses=error_responses(401, 422, 503))
def cashflow(
    user: CurrentUser, db: DbSession, days: Annotated[int, Query(ge=7, le=60)] = 30
) -> CashflowResponse:
    """Daily projected cash balance from tomorrow for `days` days, with low-balance warnings.
    Needs at least one liquid account with a balance (422 BALANCE_REQUIRED otherwise)."""
    return svc.cashflow(db, user.id, days)
