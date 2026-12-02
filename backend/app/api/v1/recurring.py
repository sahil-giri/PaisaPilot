"""/api/v1/recurring (M1): tracked recurring payments, detected candidates, upcoming bills."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.schemas.common import error_responses
from app.schemas.recurring import (
    CandidateConfirm,
    CandidateList,
    RecurringCreate,
    RecurringList,
    RecurringOut,
    RecurringUpdate,
    UpcomingBills,
)
from app.services import recurring as svc

router = APIRouter(prefix="/recurring", tags=["recurring"])


@router.get("", response_model=RecurringList, responses=error_responses(401, 422, 503))
def list_recurring(user: CurrentUser, db: DbSession) -> RecurringList:
    """Tracked recurring payments (ordered by name) plus amount-change alerts."""
    return svc.list_recurring(db, user.id)


@router.post(
    "",
    response_model=RecurringOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 404, 409, 422, 503),
)
def create_recurring(body: RecurringCreate, user: CurrentUser, db: DbSession) -> RecurringOut:
    """Track a recurring payment manually (any frequency, including quarterly and yearly)."""
    return svc.to_out(svc.create_recurring(db, user.id, body), svc.today_ist())


@router.get("/candidates", response_model=CandidateList, responses=error_responses(401, 422, 503))
def list_candidates(user: CurrentUser, db: DbSession) -> CandidateList:
    """Monthly and weekly patterns detected in the last 365 days that are not tracked yet.
    Calculated on request; nothing is saved."""
    return svc.list_candidates(db, user.id)


@router.post(
    "/candidates/confirm",
    response_model=RecurringOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 404, 409, 422, 503),
)
def confirm_candidate(body: CandidateConfirm, user: CurrentUser, db: DbSession) -> RecurringOut:
    """Start tracking a detected candidate (source "detected")."""
    return svc.to_out(svc.confirm_candidate(db, user.id, body), svc.today_ist())


@router.get("/upcoming", response_model=UpcomingBills, responses=error_responses(401, 422, 503))
def upcoming_bills(
    user: CurrentUser,
    db: DbSession,
    days: Annotated[int, Query(ge=7, le=60)] = 30,
) -> UpcomingBills:
    """For each active payment: its current billing cycle's due date (the latest one on or
    before today, so an unpaid bill stays overdue) and every due date up to `days` ahead, with
    status paid / overdue / due_soon / scheduled."""
    return svc.upcoming(db, user.id, days)


@router.patch(
    "/{recurring_id}",
    response_model=RecurringOut,
    responses=error_responses(401, 404, 409, 422, 503),
)
def update_recurring(
    recurring_id: UUID, body: RecurringUpdate, user: CurrentUser, db: DbSession
) -> RecurringOut:
    return svc.to_out(svc.update_recurring(db, user.id, recurring_id, body), svc.today_ist())


@router.delete(
    "/{recurring_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 404, 503),
)
def delete_recurring(recurring_id: UUID, user: CurrentUser, db: DbSession) -> Response:
    """Stop tracking. Linked transactions are kept and unlinked."""
    svc.delete_recurring(db, user.id, recurring_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
