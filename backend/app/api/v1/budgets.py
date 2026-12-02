"""/api/v1/budgets (M2): monthly category budgets with utilisation, status and alerts."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.budget import (
    BudgetCreate,
    BudgetList,
    BudgetOut,
    BudgetRecommendationList,
    BudgetUpdate,
)
from app.schemas.common import error_responses
from app.services import budgets as svc

router = APIRouter(prefix="/budgets", tags=["budgets"])
Month = Annotated[str | None, Query(description="YYYY-MM; default: the current month (IST)")]


@router.get("", response_model=BudgetList, responses=error_responses(401, 422, 503))
def list_budgets(user: CurrentUser, db: DbSession, month: Month = None) -> BudgetList:
    """The month's budgets with spent, remaining, utilisation, status, a summary and alerts."""
    return svc.list_budgets(db, user.id, svc.parse_budget_month(month))


@router.post(
    "",
    response_model=BudgetOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 404, 409, 422, 503),
)
def create_budget(body: BudgetCreate, user: CurrentUser, db: DbSession) -> BudgetOut:
    return svc.create_budget(db, user.id, body)


@router.get(
    "/recommendations",
    response_model=BudgetRecommendationList,
    responses=error_responses(401, 422, 503),
)
def recommendations(user: CurrentUser, db: DbSession, month: Month = None):
    """Suggested limits from the median of the previous 3 months' spending."""
    return svc.recommendations(db, user.id, svc.parse_budget_month(month))


@router.patch(
    "/{budget_id}", response_model=BudgetOut, responses=error_responses(401, 404, 422, 503)
)
def update_budget(budget_id: UUID, body: BudgetUpdate, user: CurrentUser, db: DbSession):
    """Change the limit. Category and month are fixed: delete and re-create to move one."""
    return svc.update_budget(db, user.id, budget_id, body)


@router.delete(
    "/{budget_id}", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(401, 404, 503)
)
def delete_budget(budget_id: UUID, user: CurrentUser, db: DbSession) -> Response:
    svc.delete_budget(db, user.id, budget_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
