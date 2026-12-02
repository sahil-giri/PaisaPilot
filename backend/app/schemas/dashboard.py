"""GET /api/v1/dashboard/overview response (API contract v0.4, additive over v0.3).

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
LeakBasis = Literal["actual_cost_change", "actual_cost", "possible_duplicate_charge"]


class DashboardAvailabilityReasons(ApiModel):
    """v0.4: why each flag is false (null when the flag is true)."""

    health_score: Literal["insufficient_data"] | None
    upcoming_bills: Literal["no_tracked_recurring_payments"] | None
    leaks: Literal["insufficient_history"] | None


class DashboardAvailability(ApiModel):
    """A flag is true only when its calculation produced a usable result for this user."""

    health_score: bool  # the health score has at least 3 measurable factors
    upcoming_bills: bool  # at least one active tracked recurring payment
    leaks: bool  # at least 2 full months of transaction history
    reasons: DashboardAvailabilityReasons  # v0.4


class DashboardHealthFactor(ApiModel):
    """One measured factor of the health score (missing factors are left out)."""

    id: str
    label: str
    score: int
    note: str


class DashboardHealthScore(ApiModel):
    """From GET /health-score (M5); null when fewer than 3 factors can be measured."""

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
    """An unpaid expense or investment due in the next 30 days, or overdue (M1)."""

    id: str  # "<recurringPaymentId>:<dueDate>"
    recurring_payment_id: UUID
    name: str
    kind: BillKind
    due_date: date
    amount: NonNegativeMoney
    amount_is_estimate: bool
    status: BillStatus


class DashboardMoneyLeak(ApiModel):
    """A money leak in the current month (M3)."""

    id: str
    title: str
    description: str
    kind: LeakKind
    estimated_monthly_loss: NonNegativeMoney  # for possible duplicates: the possible extra charge
    basis: LeakBasis  # v0.4: only actual_cost* count toward leaksMonthlyTotal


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
    upcoming_bills_total: NonNegativeMoney | None  # null exactly when unavailable
    leaks: list[DashboardMoneyLeak]  # [] while unavailable
    leaks_monthly_total: NonNegativeMoney | None  # actual costs only; null when unavailable
    algorithm_version: str
