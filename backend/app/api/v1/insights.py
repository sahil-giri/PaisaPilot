"""/api/v1/insights (M3): spending analysis, unusual expenses, money leaks and alerts."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import error_responses
from app.schemas.insights import InsightAlerts, InsightSummary, LeakList, SpendingInsights
from app.services import insights as svc

router = APIRouter(prefix="/insights", tags=["insights"])
Month = Annotated[
    str | None, Query(description="YYYY-MM, not in the future; default: the current month (IST)")
]
ERRORS = error_responses(401, 422, 503)


@router.get("/spending", response_model=SpendingInsights, responses=ERRORS)
def spending(user: CurrentUser, db: DbSession, month: Month = None) -> SpendingInsights:
    """Spending by category vs the previous period, biggest movers, unusual expenses and a
    recurring-payment summary."""
    return svc.spending(db, user.id, svc.parse_insight_month(month))


@router.get("/leaks", response_model=LeakList, responses=ERRORS)
def leaks(user: CurrentUser, db: DbSession, month: Month = None) -> LeakList:
    """Price rises on recurring payments, bank fees and possible duplicate charges."""
    return svc.leaks(db, user.id, svc.parse_insight_month(month))


@router.get("/alerts", response_model=InsightAlerts, responses=ERRORS)
def alerts(user: CurrentUser, db: DbSession, month: Month = None) -> InsightAlerts:
    """Budget, leak and unusual-expense alerts for the month, most serious first."""
    return svc.alerts(db, user.id, svc.parse_insight_month(month))


@router.get("/summary", response_model=InsightSummary, responses=ERRORS)
def summary(user: CurrentUser, db: DbSession, month: Month = None) -> InsightSummary:
    """One dashboard-ready snapshot: spending, budgets, leaks, unusual expenses, alert counts."""
    return svc.summary(db, user.id, svc.parse_insight_month(month))
