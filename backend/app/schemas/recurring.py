"""Recurring payments (M1): tracked payments, detected candidates and upcoming bills."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.core.time import EARLIEST_TXN_DATE
from app.models.enums import Frequency, RecurringKind, RecurringSource, TxnType
from app.schemas.common import (
    Alert,
    ApiModel,
    ApiRequest,
    Money,
    NonNegativeMoney,
    PositiveMoney,
    Ratio,
    camel,
)
from app.schemas.transaction import Merchant

RecurringTxnType = Literal["expense", "income", "investment"]  # transfers are not recurring
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
DayOfMonth = Annotated[int, Field(strict=True, ge=1, le=31)]
StrictBool = Annotated[bool, Field(strict=True)]


def _not_too_early(value: date) -> date:
    if value < EARLIEST_TXN_DATE:
        raise ValueError(f"date must be on or after {EARLIEST_TXN_DATE.isoformat()}")
    return value


ScheduleDate = Annotated[date, AfterValidator(_not_too_early)]


class RecurringOut(ApiModel):
    id: UUID
    name: str
    kind: RecurringKind
    txn_type: TxnType
    amount: NonNegativeMoney
    frequency: Frequency
    day_of_month: int | None
    start_date: date
    end_date: date | None
    merchant: str | None
    category_id: UUID | None
    account_id: UUID | None
    is_active: bool
    source: RecurringSource
    next_due_date: date | None  # computed from today (India time); null if ended or inactive


class RecurringList(ApiModel):
    items: list[RecurringOut]
    alerts: list[Alert]  # amount changes on tracked payments


class RecurringCreate(ApiRequest):
    name: Name
    kind: RecurringKind
    txn_type: RecurringTxnType
    amount: PositiveMoney
    frequency: Frequency
    day_of_month: DayOfMonth | None = None  # monthly/quarterly/yearly; default: startDate's day
    start_date: ScheduleDate
    end_date: ScheduleDate | None = None
    merchant: Merchant = None
    category_id: UUID | None = None
    account_id: UUID | None = None
    is_active: StrictBool = True


_NOT_NULLABLE = ("name", "kind", "txn_type", "amount", "frequency", "start_date", "is_active")


class RecurringUpdate(ApiRequest):
    """Partial update; schedule rules are checked on the resulting payment."""

    name: Name | None = None
    kind: RecurringKind | None = None
    txn_type: RecurringTxnType | None = None
    amount: PositiveMoney | None = None
    frequency: Frequency | None = None
    day_of_month: DayOfMonth | None = None
    start_date: ScheduleDate | None = None
    end_date: ScheduleDate | None = None
    merchant: Merchant = None
    category_id: UUID | None = None
    account_id: UUID | None = None
    is_active: StrictBool | None = None

    @model_validator(mode="after")
    def _no_nulls(self) -> "RecurringUpdate":
        for field in _NOT_NULLABLE:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{camel(field)} cannot be null")
        return self


class AmountChangeOut(ApiModel):
    previous_amount: NonNegativeMoney
    latest_amount: NonNegativeMoney
    change: Money  # signed: latest - previous
    change_ratio: Ratio | None
    is_significant: bool  # >= 5% and >= Rs 10


class CandidateOut(ApiModel):
    match_key: str
    name: str
    merchant: str
    txn_type: TxnType
    suggested_kind: RecurringKind
    frequency: Literal["monthly", "weekly"]
    day_of_month: int | None
    weekday: str | None
    typical_amount: NonNegativeMoney
    latest_amount: NonNegativeMoney
    amount_change: AmountChangeOut | None
    occurrences: int
    first_seen: date
    last_seen: date
    next_due_date: date | None
    confidence: Ratio
    is_subscription: bool
    category_id: UUID | None
    account_id: UUID | None


class CandidateList(ApiModel):
    as_of: date
    algorithm_version: str
    items: list[CandidateOut]


class CandidateConfirm(ApiRequest):
    match_key: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    name: Name | None = None  # default: the merchant name
    kind: RecurringKind | None = None  # default: suggestedKind


class BillOut(ApiModel):
    id: str  # "<recurringPaymentId>:<dueDate>"
    recurring_payment_id: UUID
    name: str
    kind: RecurringKind
    txn_type: TxnType
    due_date: date
    amount: NonNegativeMoney
    amount_is_estimate: bool
    status: Literal["paid", "overdue", "due_soon", "scheduled"]
    paid_transaction_id: UUID | None


class UpcomingBills(ApiModel):
    as_of: date
    days: int
    items: list[BillOut]
    total_due: NonNegativeMoney  # unpaid expense and investment bills in the list
