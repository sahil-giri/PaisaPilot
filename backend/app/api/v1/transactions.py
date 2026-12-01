from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response, status

from app.api.deps import CurrentUser, DbSession
from app.models.enums import TxnType
from app.schemas.common import error_responses
from app.schemas.transaction import (
    TransactionCreate,
    TransactionOut,
    TransactionPage,
    TransactionUpdate,
)
from app.services import transactions as svc

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.post(
    "",
    response_model=TransactionOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 404, 422),
)
def create_transaction(body: TransactionCreate, user: CurrentUser, db: DbSession):
    return svc.create_transaction(db, user.id, body)


@router.get("", response_model=TransactionPage, responses=error_responses(401, 422))
def list_transactions(
    user: CurrentUser,
    db: DbSession,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
    date_from: Annotated[date | None, Query(alias="dateFrom", description="Inclusive")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo", description="Inclusive")] = None,
    category_id: Annotated[
        list[UUID] | None,
        Query(alias="categoryId", description="Repeat to match any of several categories"),
    ] = None,
    txn_type: Annotated[TxnType | None, Query(alias="txnType")] = None,
    account_id: Annotated[UUID | None, Query(alias="accountId")] = None,
    search: Annotated[
        str | None, Query(min_length=1, max_length=100, description="Description or merchant")
    ] = None,
):
    svc.validate_date_range(date_from, date_to)
    filters = svc.TransactionFilters(
        date_from=date_from,
        date_to=date_to,
        category_ids=tuple(category_id or ()),
        txn_type=txn_type,
        account_id=account_id,
        search=search,
    )
    items, total, total_pages = svc.list_transactions(db, user.id, filters, page, page_size)
    return TransactionPage(
        items=[TransactionOut.model_validate(t) for t in items],
        page=page,
        page_size=page_size,
        total_items=total,
        total_pages=total_pages,
    )


@router.get("/{txn_id}", response_model=TransactionOut, responses=error_responses(401, 404))
def get_transaction(txn_id: UUID, user: CurrentUser, db: DbSession):
    return svc.get_transaction(db, user.id, txn_id)


@router.patch("/{txn_id}", response_model=TransactionOut, responses=error_responses(401, 404, 422))
def update_transaction(txn_id: UUID, body: TransactionUpdate, user: CurrentUser, db: DbSession):
    return svc.update_transaction(db, user.id, txn_id, body)


@router.delete(
    "/{txn_id}", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(401, 404)
)
def delete_transaction(txn_id: UUID, user: CurrentUser, db: DbSession) -> Response:
    svc.delete_transaction(db, user.id, txn_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
