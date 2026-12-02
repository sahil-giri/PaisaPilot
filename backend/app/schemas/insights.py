"""Spending intelligence (M3): month-on-month spending, unusual expenses, leaks, alerts."""

from datetime import date
from typing import Literal
from uuid import UUID

from app.schemas.budget import BudgetSummary
from app.schemas.common import Alert, ApiModel, Money, NonNegativeMoney, Ratio


class Period(ApiModel):
    date_from: date
    date_to: date


class CategoryChangeOut(ApiModel):
    category_id: UUID | None  # null = Uncategorised
    category: str
    amount: NonNegativeMoney
    share: Ratio  # of this period's spending
    transaction_count: int
    previous_amount: NonNegativeMoney
    change: Money  # signed
    change_ratio: Ratio | None  # null when there was no spending in the previous period
    is_new: bool  # no spending in this category in the previous period


class UnusualExpenseOut(ApiModel):
    transaction_id: UUID | None
    date: date
    merchant: str | None
    category_id: UUID
    category: str
    amount: NonNegativeMoney
    typical_amount: NonNegativeMoney
    times_typical: Ratio | None  # e.g. 6.2 = 6.2x the typical amount
    history_count: int
    score: Ratio | None  # robust z-score; null when the regular-spending rule applied
    rule: Literal["robust_z", "far_above_regular_spending"]
    explanation: str


class RecurringSummary(ApiModel):
    """From tracked recurring payments (M1), as monthly equivalents."""

    active_count: int
    monthly_outflow: NonNegativeMoney  # active expense and investment payments
    subscription_count: int
    subscriptions_monthly: NonNegativeMoney


class SpendingInsights(ApiModel):
    month: str
    as_of: date
    algorithm_version: str
    is_partial_month: bool  # current month: compared month-to-date
    period: Period
    compared_to: Period
    total_spent: NonNegativeMoney
    previous_total_spent: NonNegativeMoney
    change: Money
    change_ratio: Ratio | None
    categories: list[CategoryChangeOut]
    biggest_increases: list[CategoryChangeOut]  # change of at least Rs 500, top 3
    biggest_decreases: list[CategoryChangeOut]
    unusual_expenses: list[UnusualExpenseOut]
    recurring: RecurringSummary


class LeakOut(ApiModel):
    id: str
    kind: Literal["subscription", "fees", "duplicate"]
    basis: Literal["actual_cost_change", "actual_cost", "possible_duplicate_charge"]
    title: str
    description: str
    amount: NonNegativeMoney  # monthly increase, fees total, or the possible extra charge
    counts_toward_total: bool  # false for possible duplicates
    transaction_ids: list[UUID]


class LeakCounts(ApiModel):
    subscription: int
    fees: int
    duplicate: int


class LeakList(ApiModel):
    month: str
    as_of: date
    algorithm_version: str
    period: Period
    items: list[LeakOut]
    actual_monthly_total: NonNegativeMoney  # price rises + fees only
    possible_duplicate_total: NonNegativeMoney  # shown separately, never a confirmed loss
    counts: LeakCounts


class AlertCounts(ApiModel):
    critical: int
    warning: int
    info: int


class InsightAlerts(ApiModel):
    month: str
    as_of: date
    items: list[Alert]  # most serious first
    counts: AlertCounts


class SpendingSnapshot(ApiModel):
    total_spent: NonNegativeMoney
    previous_total_spent: NonNegativeMoney
    change_ratio: Ratio | None
    top_category: str | None


class LeakSnapshot(ApiModel):
    count: int
    actual_monthly_total: NonNegativeMoney
    possible_duplicate_total: NonNegativeMoney


class InsightSummary(ApiModel):
    """Everything a dashboard card needs for the month, in one call."""

    month: str
    as_of: date
    is_partial_month: bool
    spending: SpendingSnapshot
    budgets: BudgetSummary
    leaks: LeakSnapshot
    unusual_expense_count: int
    alert_counts: AlertCounts
