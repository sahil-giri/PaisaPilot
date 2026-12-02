"""/api/v1/health-score (M5): the financial health score with six explained factors."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import error_responses
from app.schemas.health import HealthScoreResponse
from app.services import health as svc

router = APIRouter(prefix="/health-score", tags=["health-score"])


@router.get("", response_model=HealthScoreResponse, responses=error_responses(401, 422, 503))
def health_score(user: CurrentUser, db: DbSession) -> HealthScoreResponse:
    """Score 0-100 from six factors, each explained, with recommendations and the change since
    last month. `score` is null when fewer than 3 factors can be measured."""
    return svc.health_score(db, user.id)
