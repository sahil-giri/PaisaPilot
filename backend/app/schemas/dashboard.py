"""GET /api/v1/dashboard/overview response (API contract v0.3).

Model names are prefixed with "Dashboard" so their OpenAPI component names never collide with
the analytics schemas.
"""

from datetime import date
from typing import Literal
from uuid import UUID

from app.schemas.common import ApiModel, Money, NonNegativeMoney, Ratio

BillStatus = Literal["overdue", "due_soon", "scheduled"]
BillKind = Literal["rent", "emi", "sip", "bill", "subscription", "insurance", "other"]
HealthBand = Literal["critical", "fragile", "steady", "strong"]
LeakKind = Literal["subscription", "fees", "interest", "duplicate", "other"]


class DashboardAvailability(ApiModel):
    health_score: bool  # false until Phase 2
    upcoming_bills: bool  # false until recurring-payment APIs exist
    leaks: bool  # false until Phase 2


class DashboardHealthFactor(ApiModel):
    """Proposed future (Phase 2)."""

    id: str
    label: str
    score: int
    note: str


class DashboardHealthScore(ApiModel):
    """Proposed future (Phase 2). Always null in v1."""

    score: int
    band: HealthBand
    change_from_last_month: int | None
    factors: list[DashboardHealthFactor]


class DashboardMonthSummary(ApiModel):
    month: str  # "YYYY-MM"
    income: NonNegativeMoney
    # Non-investment expenses month to date; excludes investments (incl. SIP) and transfers.
    expenses: NonNegativeMoney
    # Investment outflows month to date; not part of expenses, not subtracted from the surplus.
    investments: NonNegativeMoney
    # netSurplusThisMonth / income (before investments); null when income is 0; may be negative.
    savings_rate: Ratio | None


class DashboardCashflowPoint(ApiModel):
    month: str  # "YYYY-MM"
    income: NonNegativeMoney
    expenses: NonNegativeMoney  # non-investment expenses


class DashboardCategorySpend(ApiModel):
    category_id: UUID | None  # null = "Uncategorised"
    category: str
    amount: NonNegativeMoney
    share: Ratio  # 0-1, rounded to 4 places; shares sum to approximately 1
    change_vs_last_month: Ratio | None  # null when there is no comparison


class DashboardUpcomingBill(ApiModel):
    """Proposed future. Never returned while availability.upcomingBills is false."""

    id: str  # "<recurringPaymentId>:<dueDate>"
    recurring_payment_id: UUID
    name: str
    kind: BillKind
    due_date: date
    amount: NonNegativeMoney
    amount_is_estimate: bool
    status: BillStatus


class DashboardMoneyLeak(ApiModel):
    """Proposed future (Phase 2). The list is always empty in v1."""

    id: str
    title: str
    description: str
    kind: LeakKind
    estimated_monthly_loss: NonNegativeMoney


class DashboardOverview(ApiModel):
    as_of: date
    currency: Literal["INR"] = "INR"
    availability: DashboardAvailability
    health_score: DashboardHealthScore | None
    this_month: DashboardMonthSummary
    # income - non-investment expenses. Investments are NOT subtracted: surplus before
    # investments, not cash remaining. May be negative.
    net_surplus_this_month: Money
    cashflow: list[DashboardCashflowPoint]  # exactly 6, oldest -> newest
    spending_by_category: list[DashboardCategorySpend]
    upcoming_bills: list[DashboardUpcomingBill]  # [] while unavailable
    upcoming_bills_total: NonNegativeMoney | None  # null while unavailable
    leaks: list[DashboardMoneyLeak]  # [] until Phase 2
    leaks_monthly_total: NonNegativeMoney | None  # null until Phase 2
    algorithm_version: str
