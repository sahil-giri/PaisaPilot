"""Transaction use-cases. Every query is scoped to the authenticated user's id."""

import math
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.financial_scope import financial_select, get_financial_owned
from app.db.scoping import get_owned, get_visible_category
from app.models.account import Account
from app.models.category import Category
from app.models.enums import TxnSource, TxnType
from app.models.transaction import Transaction
from app.schemas.transaction import TransactionCreate, TransactionUpdate


@dataclass(frozen=True)
class TransactionFilters:
    date_from: date | None = None
    date_to: date | None = None
    category_ids: tuple[UUID, ...] = field(default_factory=tuple)
    txn_type: TxnType | None = None
    account_id: UUID | None = None
    search: str | None = None


def validate_date_range(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise AppError(422, "INVALID_DATE_RANGE", "dateFrom must be on or before dateTo")


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _filter_conditions(f: TransactionFilters) -> list[ColumnElement[bool]]:
    conds: list[ColumnElement[bool]] = []
    if f.date_from:
        conds.append(Transaction.txn_date >= f.date_from)
    if f.date_to:
        conds.append(Transaction.txn_date <= f.date_to)
    if f.category_ids:
        conds.append(Transaction.category_id.in_(f.category_ids))
    if f.txn_type:
        conds.append(Transaction.txn_type == f.txn_type)
    if f.account_id:
        conds.append(Transaction.account_id == f.account_id)
    if f.search:
        pattern = f"%{_escape_like(f.search.strip())}%"
        conds.append(
            or_(
                Transaction.description.ilike(pattern, escape="\\"),
                Transaction.merchant.ilike(pattern, escape="\\"),
            )
        )
    return conds


def list_query(user_id: UUID, f: TransactionFilters) -> Select[tuple[Transaction]]:
    """Newest first; created_at and id break ties so pagination is stable."""
    return (
        financial_select(Transaction, user_id)
        .where(*_filter_conditions(f))
        .order_by(Transaction.txn_date.desc(), Transaction.created_at.desc(), Transaction.id.desc())
    )


def count_query(user_id: UUID, f: TransactionFilters) -> Select[tuple[int]]:
    return select(func.count()).select_from(
        financial_select(Transaction, user_id).where(*_filter_conditions(f)).subquery()
    )


def list_transactions(
    db: Session, user_id: UUID, f: TransactionFilters, page: int, page_size: int
) -> tuple[list[Transaction], int, int]:
    validate_date_range(f.date_from, f.date_to)
    total = db.scalar(count_query(user_id, f)) or 0
    items = list(db.scalars(list_query(user_id, f).limit(page_size).offset((page - 1) * page_size)))
    total_pages = math.ceil(total / page_size) if total else 0
    return items, total, total_pages


def _not_found() -> AppError:
    return AppError(404, "TRANSACTION_NOT_FOUND", "Transaction not found")


def get_transaction(db: Session, user_id: UUID, txn_id: UUID) -> Transaction:
    txn = get_financial_owned(db, Transaction, txn_id, user_id)
    if txn is None:
        raise _not_found()
    return txn


def _resolve_category(db: Session, user_id: UUID, category_id: UUID | None) -> Category | None:
    if category_id is None:
        return None
    category = get_visible_category(db, category_id, user_id)
    if category is None:
        raise AppError(404, "CATEGORY_NOT_FOUND", "Category not found")
    return category


def _check_account(
    db: Session, user_id: UUID, account_id: UUID | None, *, is_demo: bool = False
) -> None:
    if account_id is None:
        return
    account = get_owned(db, Account, account_id, user_id)
    if account is None or account.is_demo != is_demo:
        raise AppError(404, "ACCOUNT_NOT_FOUND", "Account not found in this dataset")


def _check_category_matches(category: Category | None, txn_type: TxnType) -> None:
    if category is not None and category.kind != txn_type:
        raise AppError(
            422,
            "CATEGORY_TYPE_MISMATCH",
            f"Category '{category.name}' is for {category.kind.value} transactions, "
            f"not {txn_type.value}",
            {"categoryKind": category.kind.value, "txnType": txn_type.value},
        )


def create_transaction(db: Session, user_id: UUID, data: TransactionCreate) -> Transaction:
    category = _resolve_category(db, user_id, data.category_id)
    _check_category_matches(category, data.txn_type)
    _check_account(db, user_id, data.account_id)
    txn = Transaction(
        user_id=user_id,
        source=TxnSource.MANUAL,
        **data.model_dump(),
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn


def update_transaction(
    db: Session, user_id: UUID, txn_id: UUID, data: TransactionUpdate
) -> Transaction:
    txn = get_transaction(db, user_id, txn_id)
    changes = data.model_dump(exclude_unset=True)

    if "category_id" in changes:
        category = _resolve_category(db, user_id, changes["category_id"])
    else:
        category = txn.category
    _check_category_matches(category, changes.get("txn_type", txn.txn_type))
    if "account_id" in changes:
        _check_account(db, user_id, changes["account_id"], is_demo=txn.source == TxnSource.DEMO)

    for key, value in changes.items():
        setattr(txn, key, value)
    db.commit()
    db.refresh(txn)
    return txn


def delete_transaction(db: Session, user_id: UUID, txn_id: UUID) -> None:
    txn = get_transaction(db, user_id, txn_id)
    db.delete(txn)
    db.commit()
