from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import error_responses
from app.schemas.dashboard import DashboardOverview
from app.services import dashboard as svc

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get(
    "/overview",
    response_model=DashboardOverview,
    responses=error_responses(401, 422, 503),
)
def overview(user: CurrentUser, db: DbSession) -> DashboardOverview:
    """Everything the dashboard shows, for the logged-in user (API contract v0.3).

    No query parameters. "This month" is month to date in IST. Health score, upcoming bills
    and leaks are not available yet (see `availability`).
    """
    return svc.get_overview(db, user.id)
