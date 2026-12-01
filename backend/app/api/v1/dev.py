"""Development-only endpoints. Every route returns 404 unless ENVIRONMENT=development, and the
router is hidden from the OpenAPI docs outside development."""

from datetime import date

from fastapi import APIRouter, Depends, status
from pydantic import Field

from app.api.deps import CurrentUser, DbSession
from app.core.time import today_ist
from app.schemas.common import ApiModel, ApiRequest, error_responses
from app.services import demo as svc


def _require_development() -> None:
    svc.ensure_development()


router = APIRouter(prefix="/dev", tags=["development only"])


class DemoDataRequest(ApiRequest):
    reset: bool = Field(
        default=False, description="Replace demo data already loaded into this account"
    )
    confirm: str | None = Field(
        default=None, description=f'Required when reset=true: exactly "{svc.RESET_CONFIRMATION}"'
    )


class DemoDataResponse(ApiModel):
    reset: bool
    date_from: date
    date_to: date
    accounts: int
    transactions: int
    recurring_payments: int
    goals: int
    budgets: int
    profile_created: bool


@router.post(
    "/demo-data",
    response_model=DemoDataResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_require_development)],
    responses=error_responses(401, 404, 409, 422),
)
def load_demo_data(user: CurrentUser, db: DbSession, body: DemoDataRequest | None = None):
    """Load fictional demo data into **your own** account only.

    Refused (409) if your account has any real data. Replacing previously loaded demo data
    needs `reset=true` and the confirmation phrase; only demo-marked rows are deleted.
    """
    body = body or DemoDataRequest()
    svc.check_reset_confirmation(body.reset, body.confirm)
    result = svc.load_demo_data(db, user.id, today_ist(), reset=body.reset, confirm=body.confirm)
    return DemoDataResponse(**result.__dict__)
