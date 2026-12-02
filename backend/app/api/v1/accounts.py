"""POST / PATCH /api/v1/accounts (M0 contract v0.2). GET /accounts stays in reference.py."""

from uuid import UUID

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.account import AccountCreate, AccountOut, AccountUpdate
from app.schemas.common import error_responses
from app.services import accounts as svc

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post(
    "",
    response_model=AccountOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 422, 503),
)
def create_account(body: AccountCreate, user: CurrentUser, db: DbSession) -> AccountOut:
    """Create an account. `currentBalance` and `balanceAsOf` are optional but go together; a
    negative balance is allowed only for credit_card and loan accounts."""
    return AccountOut.model_validate(svc.create_account(db, user.id, body))


@router.patch(
    "/{account_id}",
    response_model=AccountOut,
    responses=error_responses(401, 404, 422, 503),
)
def update_account(
    account_id: UUID, body: AccountUpdate, user: CurrentUser, db: DbSession
) -> AccountOut:
    """Partial update. Fields left out are unchanged, so unrelated fields can be updated
    without resending the balance. Another user's account returns 404 ACCOUNT_NOT_FOUND."""
    return AccountOut.model_validate(svc.update_account(db, user.id, account_id, body))
