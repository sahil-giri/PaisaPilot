"""Forecasting (M4): monthly forecasts and the daily cash-flow projection. Every forecast
figure is an estimate; actual figures are labelled as such."""

from datetime import date
from typing import Literal
from uuid import UUID

from app.schemas.common import Alert, ApiModel, Money, NonNegativeMoney, Ratio

DISCLAIMER = (
    "Estimates based on your recorded transactions and tracked recurring payments; "
    "not financial advice."
)


class FlowsOut(ApiModel):
    income: NonNegativeMoney
    expenses: NonNegativeMoney
    investments: NonNegativeMoney


class MonthForecastOut(ApiModel):
    month: str  # "YYYY-MM"
    income: NonNegativeMoney
    expenses: NonNegativeMoney
    investments: NonNegativeMoney
    net_surplus: Money  # income - expenses (before investments)
    cash_after_investments: Money  # net_surplus - investments
    recurring: FlowsOut  # from tracked recurring payments due that month
    variable: FlowsOut  # median of recent non-recurring months
    projected_closing_balance: Money | None  # null when no liquid account has a balance


class CheckOut(ApiModel):
    code: Literal["history_months", "recurring_coverage", "regular_income"]
    met: bool
    message: str


class ConfidenceOut(ApiModel):
    level: Literal["high", "medium", "low"]
    checks: list[CheckOut]


class BacktestMonthOut(ApiModel):
    month: str
    actual: NonNegativeMoney
    forecast: NonNegativeMoney
    absolute_error: NonNegativeMoney
    percentage_error: Ratio | None  # null when actual expenses were 0


class AccuracyOut(ApiModel):
    method: Literal["backtest"] = "backtest"
    months_evaluated: int
    expenses_wape: Ratio | None  # sum |forecast - actual| / sum actual
    reason: Literal["no_actual_expenses"] | None
    per_month: list[BacktestMonthOut]


class AccountBalanceOut(ApiModel):
    account_id: UUID
    name: str
    entered_balance: Money
    balance_as_of: date
    balance_today: Money  # entered balance + transactions on the account since then
    is_stale: bool  # entered more than 30 days ago


class BalanceOut(ApiModel):
    starting_balance: Money | None  # today's total across liquid accounts with a balance
    accounts: list[AccountBalanceOut]
    accounts_without_balance: list[str]
    unassigned_transaction_count: int  # transactions without an account since the oldest balance
    stale_count: int


class ForecastResponse(ApiModel):
    as_of: date
    algorithm_version: str
    horizon_months: int
    history_months: list[str]  # the months the variable baseline came from
    forecasts: list[MonthForecastOut]
    confidence: ConfidenceOut
    accuracy: AccuracyOut | None
    accuracy_unavailable_reason: Literal["insufficient_history"] | None
    balance: BalanceOut
    alerts: list[Alert]  # low-balance warnings within the horizon
    disclaimer: str = DISCLAIMER


class DayOut(ApiModel):
    date: date
    inflow: NonNegativeMoney
    outflow: NonNegativeMoney
    balance: Money


class CashflowResponse(ApiModel):
    as_of: date
    algorithm_version: str
    days: int
    starting_balance: Money
    ending_balance: Money
    low_balance_threshold: NonNegativeMoney
    threshold_source: Literal["profile", "default"]
    minimum_balance: Money
    minimum_balance_date: date
    first_low_balance_date: date | None
    balance: BalanceOut
    daily: list[DayOut]
    alerts: list[Alert]
    disclaimer: str = DISCLAIMER
