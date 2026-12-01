from datetime import date
from typing import Literal
from uuid import UUID

from app.models.enums import TxnType
from app.schemas.common import ApiModel, Money, Ratio


class Period(ApiModel):
    date_from: date
    date_to: date


class MerchantSpendOut(ApiModel):
    merchant: str
    total_spent: Money
    transaction_count: int


class SummaryOut(ApiModel):
    period: Period
    currency: Literal["INR"] = "INR"
    total_income: Money
    total_expenses: Money
    total_investments: Money
    total_transfers: Money
    net_savings: Money
    net_cash_flow: Money
    savings_rate: Ratio | None
    transaction_count: int
    top_merchants: list[MerchantSpendOut]
    algorithm_version: str


class CategorySpendOut(ApiModel):
    category_id: UUID | None
    slug: str
    name: str
    group: str
    total: Money
    transaction_count: int
    share: Ratio


class CategoriesOut(ApiModel):
    period: Period
    currency: Literal["INR"] = "INR"
    txn_type: TxnType
    total: Money
    items: list[CategorySpendOut]
    algorithm_version: str


class MonthTrendOut(ApiModel):
    month: str  # "YYYY-MM"
    income: Money
    expenses: Money
    investments: Money
    net_savings: Money
    net_cash_flow: Money
    savings_rate: Ratio | None


class TrendsOut(ApiModel):
    currency: Literal["INR"] = "INR"
    months: list[MonthTrendOut]
    algorithm_version: str
