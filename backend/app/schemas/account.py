"""Accounts (M0 contract v0.2).

Balances are user-entered snapshots, not live bank balances: `currentBalance` is always paired
with `balanceAsOf`, the date it was true. Sign convention: a balance is what the user has, so
credit-card dues and loan outstanding are negative; only credit_card and loan accounts may be
negative (checked by the service against the resulting account).
"""

from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.core.time import EARLIEST_TXN_DATE, today_ist
from app.models.enums import AccountType
from app.schemas.common import ApiModel, ApiRequest, Money, camel


class AccountOut(ApiModel):
    # Existing fields, unchanged and in the same order
    id: UUID
    name: str
    account_type: AccountType
    institution: str | None
    last4: str | None
    is_active: bool
    # Added in M0 (migration 0003): a user-entered snapshot and the date it was true.
    # Both are null when no balance has been entered.
    current_balance: Money | None
    balance_as_of: date | None


class AccountList(ApiModel):
    items: list[AccountOut]


# ---------- request rules ----------------------------------------------------------------


def _valid_balance_date(value: date) -> date:
    if value < EARLIEST_TXN_DATE:
        raise ValueError(f"balanceAsOf must be on or after {EARLIEST_TXN_DATE.isoformat()}")
    if value > today_ist():
        raise ValueError("balanceAsOf cannot be in the future (India time)")
    return value


def _blank_to_none(value: str | None) -> str | None:
    return value or None


AccountName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Institution = Annotated[
    Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None,
    AfterValidator(_blank_to_none),
]
# Only the last 4 digits of any account or card number are ever accepted or stored.
Last4 = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
BalanceAsOf = Annotated[date, AfterValidator(_valid_balance_date)]
StrictBool = Annotated[bool, Field(strict=True)]

BALANCE_FIELDS = ("current_balance", "balance_as_of")
PAIR_ERROR = "currentBalance and balanceAsOf must be provided together"


def _check_balance_pair(model: ApiRequest) -> None:
    """Applies only when the request includes either balance key: then both keys must be
    present and both set or both null. A request with neither key leaves the balance alone."""
    sent = [f for f in BALANCE_FIELDS if f in model.model_fields_set]
    if not sent:
        return
    if len(sent) == 1:
        raise ValueError(PAIR_ERROR)
    if (model.current_balance is None) != (model.balance_as_of is None):
        raise ValueError(PAIR_ERROR)


class AccountCreate(ApiRequest):
    name: AccountName
    account_type: AccountType
    institution: Institution = None
    last4: Last4 | None = None
    is_active: StrictBool = True
    current_balance: Money | None = None
    balance_as_of: BalanceAsOf | None = None

    @model_validator(mode="after")
    def _balance_pair(self) -> "AccountCreate":
        _check_balance_pair(self)
        return self


_NOT_NULLABLE_ON_UPDATE = ("name", "account_type", "is_active")


class AccountUpdate(ApiRequest):
    """Partial update: only the fields present in the request change. Unrelated fields can be
    updated without resending the balance."""

    name: AccountName | None = None
    account_type: AccountType | None = None
    institution: Institution = None
    last4: Last4 | None = None
    is_active: StrictBool | None = None
    current_balance: Money | None = None
    balance_as_of: BalanceAsOf | None = None

    @model_validator(mode="after")
    def _rules(self) -> "AccountUpdate":
        for field in _NOT_NULLABLE_ON_UPDATE:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{camel(field)} cannot be null")
        _check_balance_pair(self)
        return self
