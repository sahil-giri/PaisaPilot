"""Budgets (M2): utilisation, status, alerts and recommendations. Pure and deterministic.

A budget is a monthly limit for one expense category; the month's total budget is the sum
of its category budgets. "Spent" is the sum of **expense** transactions in that category and
month (income, investments and transfers never count, so a refund recorded as income does
not reduce spending; this matches the analytics and dashboard figures).

Status (checked in this order):
- exceeded: spent > limit
- warning: utilisation >= 80%, or (current month, from the 5th) projected spend > limit
- healthy: otherwise
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from app.core.money import quantize_money
from app.core.time import add_months, month_end, month_start
from app.engines import schedule, stats
from app.engines.analytics import TxnRecord
from app.models.enums import TxnType

ALGORITHM_VERSION = "budgets-1.0"
WARNING_UTILIZATION = Decimal("0.80")
PROJECTION_FROM_DAY = 5  # no projection before the 5th: too little of the month has passed
RECOMMENDATION_MONTHS = 3
MIN_HISTORY_MONTHS = 2
ESSENTIAL_FACTOR = Decimal("1.05")
DISCRETIONARY_FACTOR = Decimal("0.90")
ROUND_TO = Decimal(100)
ZERO = Decimal("0.00")

BudgetStatus = Literal["healthy", "warning", "exceeded"]
MonthPhase = Literal["past", "current", "future"]


@dataclass(frozen=True)
class BudgetLine:
    budget_id: UUID
    category_id: UUID
    limit: Decimal


@dataclass(frozen=True)
class BudgetUsage:
    budget_id: UUID
    category_id: UUID
    limit: Decimal
    spent: Decimal
    remaining: Decimal  # max(0, limit - spent)
    over_by: Decimal  # max(0, spent - limit)
    utilization: Decimal  # spent / limit, 4 places (can exceed 1)
    projected_spend: Decimal | None
    status: BudgetStatus
    transaction_count: int


@dataclass(frozen=True)
class BudgetTotals:
    limit: Decimal
    spent: Decimal
    remaining: Decimal
    over_by: Decimal
    utilization: Decimal | None
    status: BudgetStatus | None  # None when there are no budgets
    counts: dict[str, int]


def month_phase(month: date, as_of: date) -> MonthPhase:
    if month > month_start(as_of):
        return "future"
    return "current" if month == month_start(as_of) else "past"


def spend_by_category(
    records: Iterable[TxnRecord], start: date, end: date
) -> dict[UUID | None, tuple[Decimal, int]]:
    """Expense totals (and counts) per category for start..end inclusive."""
    totals: dict[UUID | None, list] = defaultdict(lambda: [ZERO, 0])
    for r in records:
        if r.txn_type == TxnType.EXPENSE and start <= r.txn_date <= end:
            totals[r.category_id][0] += r.amount
            totals[r.category_id][1] += 1
    return {k: (quantize_money(v[0]), v[1]) for k, v in totals.items()}


def projected_spend(spent: Decimal, month: date, as_of: date) -> Decimal | None:
    """Current month only, from the 5th: spent / share of the month elapsed. Past months
    return the actual spend; future months and the first 4 days return None."""
    phase = month_phase(month, as_of)
    if phase == "past":
        return spent
    if phase == "future" or as_of.day < PROJECTION_FROM_DAY:
        return None
    return quantize_money(spent / schedule.month_elapsed_fraction(as_of))


def budget_status(spent: Decimal, limit: Decimal, projected: Decimal | None) -> BudgetStatus:
    if spent > limit:
        return "exceeded"
    if spent / limit >= WARNING_UTILIZATION or (projected is not None and projected > limit):
        return "warning"
    return "healthy"


def evaluate(
    lines: Sequence[BudgetLine], records: Iterable[TxnRecord], month: date, as_of: date
) -> list[BudgetUsage]:
    """Usage of each budget in `month` (up to as_of for the current month)."""
    end = min(month_end(month), as_of)
    spend = spend_by_category(records, month, end) if month <= end else {}
    out = []
    for line in lines:
        spent, count = spend.get(line.category_id, (ZERO, 0))
        projected = projected_spend(spent, month, as_of)
        out.append(
            BudgetUsage(
                budget_id=line.budget_id,
                category_id=line.category_id,
                limit=line.limit,
                spent=spent,
                remaining=max(ZERO, quantize_money(line.limit - spent)),
                over_by=max(ZERO, quantize_money(spent - line.limit)),
                utilization=stats.safe_ratio(spent, line.limit) or ZERO,
                projected_spend=projected,
                status=budget_status(spent, line.limit, projected),
                transaction_count=count,
            )
        )
    return out


def totals(usages: Sequence[BudgetUsage]) -> BudgetTotals:
    limit = sum((u.limit for u in usages), ZERO)
    spent = sum((u.spent for u in usages), ZERO)
    counts = {"healthy": 0, "warning": 0, "exceeded": 0}
    for u in usages:
        counts[u.status] += 1
    overall: BudgetStatus | None = None
    if usages:
        overall = (
            "exceeded" if counts["exceeded"] else "warning" if counts["warning"] else "healthy"
        )
    return BudgetTotals(
        limit=quantize_money(limit),
        spent=quantize_money(spent),
        remaining=max(ZERO, quantize_money(limit - spent)),
        over_by=max(ZERO, quantize_money(spent - limit)),
        utilization=stats.safe_ratio(spent, limit),
        status=overall,
        counts=counts,
    )


# ---------- recommendations ------------------------------------------------------------------


@dataclass(frozen=True)
class Recommendation:
    category_id: UUID
    months_of_history: int
    median_monthly_spend: Decimal | None
    recommended_limit: Decimal | None
    basis: Literal[
        "essential_plus_5_percent", "discretionary_minus_10_percent", "insufficient_history"
    ]


def recommend(
    records: Iterable[TxnRecord],
    month: date,
    essential: Mapping[UUID, bool],
    extra_categories: Iterable[UUID] = (),
) -> list[Recommendation]:
    """Per expense category: the median of the last 3 full months before `month` x 1.05
    (essential) or x 0.90 (discretionary), rounded up to Rs 100.

    Only months in which the user recorded any transaction count as history (so months
    before they started using the app are not treated as zero spending). Fewer than 2 such
    months gives `insufficient_history`. Categories: those with expense spending in the
    window, plus `extra_categories` (e.g. categories that already have a budget)."""
    records = list(records)
    months = [add_months(month, -i) for i in range(RECOMMENDATION_MONTHS, 0, -1)]
    active = [m for m in months if any(month_start(r.txn_date) == m for r in records)]
    per_month = {m: spend_by_category(records, m, month_end(m)) for m in active}
    categories = {c for spend in per_month.values() for c in spend if c is not None} | set(
        extra_categories
    )
    out = []
    for cid in sorted(categories, key=str):
        if len(active) < MIN_HISTORY_MONTHS:
            out.append(Recommendation(cid, len(active), None, None, "insufficient_history"))
            continue
        values = [per_month[m].get(cid, (ZERO, 0))[0] for m in active]
        median = quantize_money(stats.median(values))
        if essential.get(cid, False):
            factor, basis = ESSENTIAL_FACTOR, "essential_plus_5_percent"
        else:
            factor, basis = DISCRETIONARY_FACTOR, "discretionary_minus_10_percent"
        limit = stats.round_up_to(median * factor, ROUND_TO) if median > 0 else None
        out.append(Recommendation(cid, len(active), median, limit, basis))
    return out
