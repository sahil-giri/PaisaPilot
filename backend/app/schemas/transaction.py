from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, StringConstraints, model_validator

from app.core.time import EARLIEST_TXN_DATE, today_ist
from app.models.enums import PaymentMode, TxnSource, TxnType
from app.schemas.category import CategorySummary
from app.schemas.common import ApiModel, ApiRequest, Money, PositiveMoney, camel


def _valid_txn_date(value: date) -> date:
    if value < EARLIEST_TXN_DATE:
        raise ValueError(f"date must be on or after {EARLIEST_TXN_DATE.isoformat()}")
    if value > today_ist():
        raise ValueError("date cannot be in the future (India time)")
    return value


def _blank_to_none(value: str | None) -> str | None:
    return value or None


TxnDate = Annotated[date, AfterValidator(_valid_txn_date)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


def _optional_text(max_length: int):
    """Optional trimmed string; blank becomes null."""
    text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=max_length)]
    return Annotated[text | None, AfterValidator(_blank_to_none)]


Merchant = _optional_text(120)
Reference = _optional_text(64)
Notes = _optional_text(500)


class TransactionCreate(ApiRequest):
    txn_type: TxnType
    amount: PositiveMoney
    txn_date: TxnDate
    description: Description
    payment_mode: PaymentMode
    merchant: Merchant = None
    category_id: UUID | None = None
    account_id: UUID | None = None
    reference: Reference = None
    notes: Notes = None


_NOT_NULLABLE = ("txn_type", "amount", "txn_date", "description", "payment_mode")


class TransactionUpdate(ApiRequest):
    """Partial update. Omitted fields are unchanged; nullable fields may be set to null."""

    txn_type: TxnType | None = None
    amount: PositiveMoney | None = None
    txn_date: TxnDate | None = None
    description: Description | None = None
    payment_mode: PaymentMode | None = None
    merchant: Merchant = None
    category_id: UUID | None = None
    account_id: UUID | None = None
    reference: Reference = None
    notes: Notes = None

    @model_validator(mode="after")
    def _required_fields_not_null(self) -> "TransactionUpdate":
        for field in _NOT_NULLABLE:
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{camel(field)} cannot be null")
        return self


class TransactionOut(ApiModel):
    id: UUID
    txn_type: TxnType
    amount: Money
    txn_date: date
    description: str
    merchant: str | None
    category: CategorySummary | None
    account_id: UUID | None
    payment_mode: PaymentMode
    reference: str | None
    notes: str | None
    source: TxnSource
    recurring_payment_id: UUID | None
    created_at: datetime
    updated_at: datetime


class TransactionPage(ApiModel):
    items: list[TransactionOut]
    page: int
    page_size: int
    total_items: int
    total_pages: int
