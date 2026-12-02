"""Budgets (M2): monthly limits per expense category, with utilisation and status."""

from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import StringConstraints

from app.schemas.common import Alert, ApiModel, ApiRequest, NonNegativeMoney, PositiveMoney, Ratio

MonthText = Annotated[str, StringConstraints(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
BudgetStatus = Literal["healthy", "warning", "exceeded"]


class BudgetCreate(ApiRequest):
    category_id: UUID
    month: MonthText  # "YYYY-MM"
    limit_amount: PositiveMoney


class BudgetUpdate(ApiRequest):
    limit_amount: PositiveMoney


class BudgetOut(ApiModel):
    id: UUID
    category_id: UUID
    category: str
    category_group: str
    is_essential: bool
    month: str  # "YYYY-MM"
    limit_amount: NonNegativeMoney
    spent: NonNegativeMoney
    remaining: NonNegativeMoney  # max(0, limit - spent)
    over_by: NonNegativeMoney  # max(0, spent - limit)
    utilization: Ratio  # spent / limit; may exceed 1
    projected_spend: NonNegativeMoney | None
    status: BudgetStatus
    transaction_count: int


class BudgetCounts(ApiModel):
    healthy: int
    warning: int
    exceeded: int


class BudgetSummary(ApiModel):
    """Totals across the month's budgets (the monthly budget = sum of category budgets)."""

    budget_count: int
    total_limit: NonNegativeMoney
    total_spent: NonNegativeMoney  # spending in budgeted categories only
    total_remaining: NonNegativeMoney
    total_over_by: NonNegativeMoney
    utilization: Ratio | None  # null when there are no budgets
    status: BudgetStatus | None  # worst status; null when there are no budgets
    counts: BudgetCounts


class BudgetList(ApiModel):
    month: str
    as_of: date
    month_phase: Literal["past", "current", "future"]
    algorithm_version: str
    items: list[BudgetOut]
    summary: BudgetSummary
    alerts: list[Alert]


class BudgetRecommendation(ApiModel):
    category_id: UUID
    category: str
    is_essential: bool
    months_of_history: int
    median_monthly_spend: NonNegativeMoney | None
    recommended_limit: NonNegativeMoney | None
    basis: Literal[
        "essential_plus_5_percent", "discretionary_minus_10_percent", "insufficient_history"
    ]
    current_limit: NonNegativeMoney | None  # the existing budget for this month, if any


class BudgetRecommendationList(ApiModel):
    month: str
    based_on_months: list[str]
    items: list[BudgetRecommendation]
