"""Dashboard overview calculations (API contract v0.3). Pure, deterministic, Decimal-only.

Everything financial is delegated to app.engines.analytics so the dashboard can never disagree
with /analytics/*:
- this month's totals        -> compute_totals (income / expenses / investments / transfers)
- net surplus, savings rate  -> Totals.net_savings, Totals.savings_rate (before investments)
- cashflow                   -> monthly_trends
- category totals and shares -> category_breakdown

The only new logic here is choosing the date windows and the month-on-month change ratio.

Windows for a given `as_of` date (IST "today"):
- fetch window:      1st of the month five months earlier .. as_of  (current + 5 previous months)
- this month:        1st of as_of's month .. as_of                  (month to date)
- comparison window: 1st of the previous month .. the same day number, clamped to that month's
                     length (31 Mar compares with 1-28 Feb, or 1-29 Feb in a leap year)
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from app.core.money import quantize_ratio
from app.core.time import add_months, month_end, month_start
from app.engines.analytics import (
    CategoryInfo,
    MonthTrend,
    Totals,
    TxnRecord,
    category_breakdown,
    compute_totals,
    monthly_trends,
)
from app.models.enums import TxnType

DASHBOARD_VERSION = "dashboard-1.1"  # 1.1: contract v0.4 (Phase 2 parts, availability reasons)
CASHFLOW_MONTHS = 6


@dataclass(frozen=True)
class DashboardCategory:
    category_id: UUID | None
    name: str
    amount: Decimal
    share: Decimal
    change_vs_last_month: Decimal | None


@dataclass(frozen=True)
class DashboardResult:
    as_of: date
    month: date  # first day of as_of's month
    this_month: Totals
    cashflow: list[MonthTrend]
    categories: list[DashboardCategory]


def fetch_window(as_of: date) -> tuple[date, date]:
    """Current month plus the five previous calendar months, ending at as_of."""
    return add_months(month_start(as_of), -(CASHFLOW_MONTHS - 1)), as_of


def comparison_window(as_of: date) -> tuple[date, date]:
    """The same days of the previous month: 1st .. min(as_of.day, length of that month)."""
    previous = add_months(month_start(as_of), -1)
    last_day = month_end(previous).day
    return previous, previous.replace(day=min(as_of.day, last_day))


def change_ratio(current: Decimal, previous: Decimal | None) -> Decimal | None:
    """(current - previous) / previous, rounded half-up to 4 places; None if no comparison."""
    if previous is None or previous <= 0:
        return None
    return quantize_ratio((current - previous) / previous)


def _between(records: Iterable[TxnRecord], start: date, end: date) -> list[TxnRecord]:
    return [r for r in records if start <= r.txn_date <= end]


def build_dashboard(
    records: Iterable[TxnRecord],
    as_of: date,
    categories: Mapping[UUID, CategoryInfo],
) -> DashboardResult:
    """Build every computed dashboard figure from the user's records (any order)."""
    window_start, window_end = fetch_window(as_of)
    window = _between(records, window_start, window_end)
    month = month_start(as_of)
    this_month = _between(window, month, as_of)
    previous = _between(window, *comparison_window(as_of))

    previous_totals = {
        c.category_id: c.total for c in category_breakdown(previous, TxnType.EXPENSE, categories)
    }
    current = category_breakdown(this_month, TxnType.EXPENSE, categories)

    return DashboardResult(
        as_of=as_of,
        month=month,
        this_month=compute_totals(this_month),
        cashflow=monthly_trends(window, as_of, CASHFLOW_MONTHS),
        categories=[
            DashboardCategory(
                category_id=c.category_id,
                name=c.name,
                amount=c.total,
                share=c.share,
                change_vs_last_month=change_ratio(c.total, previous_totals.get(c.category_id)),
            )
            for c in current
        ],
    )
