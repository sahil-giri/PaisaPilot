"""Account create / update (M0 contract v0.2). Every lookup is scoped to the authenticated
user's id; another user's account is reported exactly like a missing one (404)."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_money
from app.db.financial_scope import financial_select
from app.models.account import Account
from app.models.enums import AccountType
from app.schemas.account import AccountCreate, AccountUpdate

# Account types whose balance may be negative (dues / outstanding). All others must be >= 0.
NEGATIVE_BALANCE_TYPES = frozenset({AccountType.CREDIT_CARD, AccountType.LOAN})


def _not_found() -> AppError:
    return AppError(404, "ACCOUNT_NOT_FOUND", "Account not found")


def check_balance_sign(account_type: AccountType, current_balance: Decimal | None) -> None:
    if (
        current_balance is not None
        and current_balance < 0
        and account_type not in NEGATIVE_BALANCE_TYPES
    ):
        raise AppError(
            422,
            "NEGATIVE_BALANCE_NOT_ALLOWED",
            "Only credit_card and loan accounts can have a negative balance",
            {"accountType": account_type.value, "currentBalance": format_money(current_balance)},
        )


def create_account(db: Session, user_id: UUID, data: AccountCreate) -> Account:
    """Accounts created through the API are always real data (is_demo = false)."""
    check_balance_sign(data.account_type, data.current_balance)
    account = Account(user_id=user_id, is_demo=False, **data.model_dump())
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


def _get_owned_for_update(db: Session, user_id: UUID, account_id: UUID) -> Account | None:
    """SELECT ... FOR UPDATE on the caller's own account. The row lock is held until commit or
    rollback, so concurrent PATCHes of one account run one after another and each checks the
    rules against the latest committed row (populate_existing refreshes any cached copy)."""
    stmt = (
        financial_select(Account, user_id)
        .where(Account.id == account_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def update_account(db: Session, user_id: UUID, account_id: UUID, data: AccountUpdate) -> Account:
    """Apply only the fields present in the request. The negative-balance rule is checked on
    the locked, latest account as it would be after the update, before anything is changed.
    is_demo is never touched (it is not an updatable field)."""
    account = _get_owned_for_update(db, user_id, account_id)
    if account is None:
        raise _not_found()

    changes = data.model_dump(exclude_unset=True)
    resulting_type = changes.get("account_type", account.account_type)
    resulting_balance = changes.get("current_balance", account.current_balance)
    check_balance_sign(resulting_type, resulting_balance)

    for field, value in changes.items():
        setattr(account, field, value)
    db.commit()
    db.refresh(account)
    return account
