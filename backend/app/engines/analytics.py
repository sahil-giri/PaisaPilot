"""Spending analytics. Pure, deterministic, Decimal-only: no database, no LLM.

Definitions (algorithm version ANALYTICS_VERSION):
- total_income      = sum of `income` transactions
- total_expenses    = sum of `expense` transactions (consumption, incl. loan EMIs)
- total_investments = sum of `investment` transactions (SIP, FD, ...). NOT an expense.
- total_transfers   = sum of `transfer` transactions. Reported for transparency only and
                      excluded from every other figure.
- net_savings       = total_income - total_expenses   (investments are part of savings)
- net_cash_flow     = total_income - total_expenses - total_investments
- savings_rate      = net_savings / total_income as a RATIO (0.2856 = 28.56 %), ROUND_HALF_UP
                      to 4 places; None when total_income is 0 (undefined, not 0). Never above
                      1; negative when spending exceeds income.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from app.core.money import quantize_money, quantize_ratio
from app.core.time import add_months, month_start
from app.models.enums import PaymentMode, TxnType

ANALYTICS_VERSION = "1.1"  # 1.1: savings rate and shares are ratios (0-1)
ZERO = Decimal("0.00")
ONE = Decimal(1)
RATIO_UNITS = 10_000  # 1.0000 in ten-thousandths


@dataclass(frozen=True)
class TxnRecord:
    txn_date: date
    txn_type: TxnType
    amount: Decimal
    category_id: UUID | None = None
    merchant: str | None = None
    # Phase 2 ledger details (filled by services.analytics.fetch_ledger; None elsewhere).
    id: UUID | None = None
    account_id: UUID | None = None
    payment_mode: PaymentMode | None = None
    reference: str | None = None
    recurring_payment_id: UUID | None = None


@dataclass(frozen=True)
class Totals:
    income: Decimal
    expenses: Decimal
    investments: Decimal
    transfers: Decimal

    @property
    def net_savings(self) -> Decimal:
        return self.income - self.expenses

    @property
    def net_cash_flow(self) -> Decimal:
        return self.income - self.expenses - self.investments

    @property
    def savings_rate(self) -> Decimal | None:
        return savings_rate(self.income, self.expenses)


def savings_rate(income: Decimal, expenses: Decimal) -> Decimal | None:
    if income <= 0:
        return None
    return quantize_ratio((income - expenses) / income)


def compute_totals(records: Iterable[TxnRecord]) -> Totals:
    sums = {t: ZERO for t in TxnType}
    for r in records:
        sums[r.txn_type] += r.amount
    return Totals(
        income=quantize_money(sums[TxnType.INCOME]),
        expenses=quantize_money(sums[TxnType.EXPENSE]),
        investments=quantize_money(sums[TxnType.INVESTMENT]),
        transfers=quantize_money(sums[TxnType.TRANSFER]),
    )


# ---------- merchants ------------------------------------------------------------------


@dataclass(frozen=True)
class MerchantSpend:
    merchant: str
    total_spent: Decimal
    transaction_count: int


def top_merchants(records: Iterable[TxnRecord], limit: int = 5) -> list[MerchantSpend]:
    """Expense transactions grouped by merchant (case/whitespace-insensitive).

    The displayed name is the most frequent spelling (ties: alphabetical). Ordered by total
    spent desc, then count desc, then name, so output is fully deterministic.
    """
    totals: dict[str, Decimal] = defaultdict(lambda: ZERO)
    counts: dict[str, int] = defaultdict(int)
    spellings: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in records:
        if r.txn_type != TxnType.EXPENSE or not r.merchant or not r.merchant.strip():
            continue
        name = " ".join(r.merchant.split())
        key = name.casefold()
        totals[key] += r.amount
        counts[key] += 1
        spellings[key][name] += 1

    rows = [
        MerchantSpend(
            merchant=min(spellings[k].items(), key=lambda kv: (-kv[1], kv[0]))[0],
            total_spent=quantize_money(totals[k]),
            transaction_count=counts[k],
        )
        for k in totals
    ]
    rows.sort(key=lambda m: (-m.total_spent, -m.transaction_count, m.merchant))
    return rows[:limit]


# ---------- categories -----------------------------------------------------------------


@dataclass(frozen=True)
class CategoryInfo:
    slug: str
    name: str
    group: str


UNCATEGORISED = CategoryInfo(slug="uncategorised", name="Uncategorised", group="Other")


@dataclass(frozen=True)
class CategorySpend:
    category_id: UUID | None
    slug: str
    name: str
    group: str
    total: Decimal
    transaction_count: int
    share: Decimal  # ratio of the type's total, 0-1


def allocate_shares(amounts: list[Decimal]) -> list[Decimal]:
    """Each amount's share of the total as a ratio with 4 decimals.

    Currently allocated so the 4-decimal shares sum to 1; the API contract only promises
    approximately 1, so callers and clients must not rely on an exact total.

    Largest-remainder method on ten-thousandths; ties go to the earlier item, so callers
    control tie-breaking by ordering the input.
    """
    total = sum(amounts, ZERO)
    if total <= 0:
        return [quantize_ratio(ZERO) for _ in amounts]
    exact = [a * RATIO_UNITS / total for a in amounts]
    floors = [int(e) for e in exact]  # amounts are positive, so int() == floor
    remaining = RATIO_UNITS - sum(floors)
    order = sorted(range(len(amounts)), key=lambda i: (-(exact[i] - floors[i]), i))
    for i in order[:remaining]:
        floors[i] += 1
    return [quantize_ratio(Decimal(f) / RATIO_UNITS) for f in floors]


def category_breakdown(
    records: Iterable[TxnRecord],
    txn_type: TxnType,
    categories: Mapping[UUID, CategoryInfo],
) -> list[CategorySpend]:
    """Totals per category for one transaction type, largest first."""
    totals: dict[UUID | None, Decimal] = defaultdict(lambda: ZERO)
    counts: dict[UUID | None, int] = defaultdict(int)
    for r in records:
        if r.txn_type != txn_type:
            continue
        key = r.category_id if r.category_id in categories else None
        totals[key] += r.amount
        counts[key] += 1

    def info(cid: UUID | None) -> CategoryInfo:
        return categories[cid] if cid is not None else UNCATEGORISED

    keys = sorted(totals, key=lambda k: (-totals[k], info(k).name, str(k)))
    shares = allocate_shares([totals[k] for k in keys])
    return [
        CategorySpend(
            category_id=k,
            slug=info(k).slug,
            name=info(k).name,
            group=info(k).group,
            total=quantize_money(totals[k]),
            transaction_count=counts[k],
            share=share,
        )
        for k, share in zip(keys, shares, strict=True)
    ]


# ---------- monthly trends -------------------------------------------------------------


@dataclass(frozen=True)
class MonthTrend:
    month: date  # first day of the month
    totals: Totals


def trend_months(end_month: date, months: int) -> list[date]:
    end = month_start(end_month)
    return [add_months(end, -i) for i in range(months - 1, -1, -1)]


def monthly_trends(records: Iterable[TxnRecord], end_month: date, months: int) -> list[MonthTrend]:
    """One row per calendar month, oldest first; months without data are all zeros."""
    buckets: dict[date, list[TxnRecord]] = {m: [] for m in trend_months(end_month, months)}
    for r in records:
        m = month_start(r.txn_date)
        if m in buckets:
            buckets[m].append(r)
    return [MonthTrend(month=m, totals=compute_totals(rs)) for m, rs in buckets.items()]
