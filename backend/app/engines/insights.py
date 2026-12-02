"""Spending intelligence (M3): month-on-month by category, unusual expenses and money leaks.
Pure and deterministic; every flag carries a plain-language explanation.

Comparison: a past month is compared with the whole previous month. The current month is
compared month-to-date with the same days of the previous month (1 Dec-2 Dec vs 1 Nov-2 Nov),
so a half-finished month is never compared with a full one.

Unusual expense (expense transactions in the month, not linked to a recurring payment):
- history: the same category over the 180 days before the transaction (it is excluded), at
  least 5 transactions;
- robust z = 0.6745 x (amount - median) / MAD; unusual if z >= 3.5 AND amount >= median + Rs 500
  AND amount >= 2 x median (a 1.5x grocery shop is not unusual, however regular the history);
- if MAD = 0 (very regular spending): unusual if amount >= 3 x median AND >= median + Rs 500.

Leaks:
- subscription price rise (from M1): basis `actual_cost_change`, the measured monthly increase;
- fees: spending in the `bank_charges` category, basis `actual_cost`;
- possible duplicate charge: basis `possible_duplicate_charge`, never added to the actual
  total. Flagged only when ALL hold: both expenses on the same date, same account (or both
  none), same non-empty normalised merchant, exactly the same amount of at least Rs 200, same
  payment mode, neither linked to a recurring payment, and references identical when both
  have one. Not flagged when the user paid that merchant that amount on 3+ separate days in
  the last 60 days (a habit such as a daily commute fare).
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from app.core.money import format_inr, quantize_money
from app.core.time import add_months, month_end
from app.engines import stats
from app.engines.analytics import CategoryInfo, TxnRecord, category_breakdown
from app.engines.dashboard import change_ratio, comparison_window
from app.engines.merchant import normalize_merchant
from app.engines.recurring import AmountChange
from app.models.enums import Frequency, TxnType

ALGORITHM_VERSION = "insights-1.0"
ZERO = Decimal("0.00")
MOVER_MIN_CHANGE = Decimal("500.00")
TOP_MOVERS = 3
UNUSUAL_HISTORY_DAYS = 180
UNUSUAL_MIN_HISTORY = 5
UNUSUAL_Z = Decimal("3.5")
UNUSUAL_MIN_EXCESS = Decimal("500.00")
UNUSUAL_FLAT_MULTIPLE = Decimal(3)
UNUSUAL_MIN_MULTIPLE = Decimal(2)
MAD_SCALE = Decimal("0.6745")
DUPLICATE_MIN_AMOUNT = Decimal("200.00")
HABIT_DAYS = 60
HABIT_MIN_DAYS = 3
MONTHLY_FACTOR = {
    Frequency.WEEKLY: Decimal(52) / Decimal(12),
    Frequency.MONTHLY: Decimal(1),
    Frequency.QUARTERLY: Decimal(1) / Decimal(3),
    Frequency.YEARLY: Decimal(1) / Decimal(12),
}

LeakKind = Literal["subscription", "fees", "duplicate"]
LeakBasis = Literal["actual_cost_change", "actual_cost", "possible_duplicate_charge"]


def fmt_date(d: date) -> str:
    return f"{d.day} {d.strftime('%b %Y')}"


# ---------- periods --------------------------------------------------------------------------


@dataclass(frozen=True)
class Periods:
    start: date
    end: date
    previous_start: date
    previous_end: date
    is_partial: bool  # the current month, compared month-to-date


def periods(month: date, as_of: date) -> Periods:
    if month_end(month) >= as_of >= month:
        prev_start, prev_end = comparison_window(as_of)
        return Periods(month, as_of, prev_start, prev_end, True)
    prev = add_months(month, -1)
    return Periods(month, month_end(month), prev, month_end(prev), False)


def _between(records: Iterable[TxnRecord], start: date, end: date) -> list[TxnRecord]:
    return [r for r in records if start <= r.txn_date <= end]


# ---------- month-on-month by category -------------------------------------------------------


@dataclass(frozen=True)
class CategoryChange:
    category_id: UUID | None
    name: str
    amount: Decimal
    share: Decimal
    transaction_count: int
    previous_amount: Decimal
    change: Decimal
    change_ratio: Decimal | None  # None when there was no spending before
    is_new: bool


@dataclass(frozen=True)
class SpendingComparison:
    periods: Periods
    total: Decimal
    previous_total: Decimal
    change: Decimal
    change_ratio: Decimal | None
    categories: list[CategoryChange]
    increases: list[CategoryChange]
    decreases: list[CategoryChange]


def compare_spending(
    records: Sequence[TxnRecord], month: date, as_of: date, categories: Mapping[UUID, CategoryInfo]
) -> SpendingComparison:
    p = periods(month, as_of)
    current = category_breakdown(_between(records, p.start, p.end), TxnType.EXPENSE, categories)
    before = category_breakdown(
        _between(records, p.previous_start, p.previous_end), TxnType.EXPENSE, categories
    )
    before_by_id = {c.category_id: c for c in before}
    seen = {c.category_id for c in current}
    rows = []
    for c in current:
        prev = before_by_id.get(c.category_id)
        prev_amount = prev.total if prev else ZERO
        rows.append(
            CategoryChange(
                c.category_id,
                c.name,
                c.total,
                c.share,
                c.transaction_count,
                prev_amount,
                quantize_money(c.total - prev_amount),
                change_ratio(c.total, prev_amount),
                prev is None,
            )
        )
    for b in before:  # categories that stopped: spent last period, nothing now
        if b.category_id not in seen:
            rows.append(
                CategoryChange(
                    b.category_id,
                    b.name,
                    ZERO,
                    Decimal("0.0000"),
                    0,
                    b.total,
                    quantize_money(-b.total),
                    Decimal("-1.0000"),
                    False,
                )
            )
    total = quantize_money(sum((c.total for c in current), ZERO))
    previous_total = quantize_money(sum((b.total for b in before), ZERO))
    movers = [r for r in rows if abs(r.change) >= MOVER_MIN_CHANGE]
    return SpendingComparison(
        periods=p,
        total=total,
        previous_total=previous_total,
        change=quantize_money(total - previous_total),
        change_ratio=change_ratio(total, previous_total),
        categories=rows,
        increases=sorted((r for r in movers if r.change > 0), key=lambda r: (-r.change, r.name))[
            :TOP_MOVERS
        ],
        decreases=sorted((r for r in movers if r.change < 0), key=lambda r: (r.change, r.name))[
            :TOP_MOVERS
        ],
    )


# ---------- unusual expenses -----------------------------------------------------------------


@dataclass(frozen=True)
class UnusualExpense:
    transaction_id: UUID | None
    txn_date: date
    merchant: str | None
    category_id: UUID
    category: str
    amount: Decimal
    typical_amount: Decimal  # median of the category's history
    times_typical: Decimal | None  # amount / typical, 1 decimal
    history_count: int
    score: Decimal | None  # robust z (2 decimals); None when the flat-history rule applied
    rule: Literal["robust_z", "far_above_regular_spending"]
    explanation: str


def unusual_expenses(
    records: Sequence[TxnRecord], start: date, end: date, categories: Mapping[UUID, CategoryInfo]
) -> list[UnusualExpense]:
    expenses = [r for r in records if r.txn_type == TxnType.EXPENSE and r.category_id is not None]
    by_category: dict[UUID, list[TxnRecord]] = defaultdict(list)
    for r in expenses:
        by_category[r.category_id].append(r)
    found = []
    for r in expenses:
        if not (start <= r.txn_date <= end) or r.recurring_payment_id is not None:
            continue
        since = r.txn_date - timedelta(days=UNUSUAL_HISTORY_DAYS)
        history = [
            h.amount
            for h in by_category[r.category_id]
            if h is not r and since <= h.txn_date < r.txn_date
        ]
        if len(history) < UNUSUAL_MIN_HISTORY:
            continue
        median = stats.median(history)
        excess = r.amount - median
        if excess < UNUSUAL_MIN_EXCESS or r.amount < UNUSUAL_MIN_MULTIPLE * median:
            continue
        spread = stats.mad(history)
        name = categories[r.category_id].name if r.category_id in categories else "Uncategorised"
        if spread > 0:
            z = MAD_SCALE * excess / spread
            if z < UNUSUAL_Z:
                continue
            score, rule = z.quantize(Decimal("0.01"), ROUND_HALF_UP), "robust_z"
        else:
            if r.amount < UNUSUAL_FLAT_MULTIPLE * median:
                continue
            score, rule = None, "far_above_regular_spending"
        times = (r.amount / median).quantize(Decimal("0.1"), ROUND_HALF_UP) if median > 0 else None
        at = f" at {r.merchant}" if r.merchant else ""
        found.append(
            UnusualExpense(
                r.id,
                r.txn_date,
                r.merchant,
                r.category_id,
                name,
                r.amount,
                quantize_money(median),
                times,
                len(history),
                score,
                rule,
                f"{format_inr(r.amount)}{at} on {fmt_date(r.txn_date)} is "
                + (f"{times}x " if times else "far above ")
                + f"your typical {name} spend of {format_inr(quantize_money(median))} "
                f"({len(history)} {name} payments in the previous {UNUSUAL_HISTORY_DAYS} days).",
            )
        )
    return sorted(found, key=lambda u: (-(u.amount - u.typical_amount), u.txn_date))


# ---------- leaks ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Leak:
    id: str
    kind: LeakKind
    basis: LeakBasis
    title: str
    description: str
    amount: Decimal  # monthly increase, fees total, or the possible extra charge
    counts_toward_total: bool  # only measured costs, never possible duplicates
    transaction_ids: tuple[UUID, ...] = ()
    details: dict = field(default_factory=dict)


def monthly_equivalent(amount: Decimal, frequency: Frequency) -> Decimal:
    return quantize_money(amount * MONTHLY_FACTOR[frequency])


def price_rise_leak(
    ref: str,
    name: str,
    change: AmountChange,
    frequency: Frequency,
    paid_on: date,
    transaction_id: UUID | None,
) -> Leak | None:
    """A measured price increase on a recurring payment (from M1)."""
    if not change.is_significant or change.change <= 0:
        return None
    per_month = monthly_equivalent(change.change, frequency)
    period = "" if frequency == Frequency.MONTHLY else f" ({frequency.value} payment)"
    return Leak(
        id=f"price_rise:{ref}:{paid_on.isoformat()}",
        kind="subscription",
        basis="actual_cost_change",
        title=f"{name} price went up",
        description=(
            f"{format_inr(change.previous)} → {format_inr(change.latest)} since "
            f"{fmt_date(paid_on)}{period}: about {format_inr(per_month)} more a month."
        ),
        amount=per_month,
        counts_toward_total=True,
        transaction_ids=(transaction_id,) if transaction_id else (),
        details={
            "previousAmount": change.previous,
            "latestAmount": change.latest,
            "frequency": frequency.value,
        },
    )


def fee_leak(
    records: Sequence[TxnRecord], start: date, end: date, fees_category: UUID
) -> Leak | None:
    fees = [
        r
        for r in _between(records, start, end)
        if r.txn_type == TxnType.EXPENSE and r.category_id == fees_category
    ]
    if not fees:
        return None
    total = quantize_money(sum((r.amount for r in fees), ZERO))
    word = "charge" if len(fees) == 1 else "charges"
    return Leak(
        id=f"fees:{start.strftime('%Y-%m')}",
        kind="fees",
        basis="actual_cost",
        title="Bank fees and charges",
        description=(
            f"{format_inr(total)} in {len(fees)} bank {word} (Fees & Charges category) "
            f"between {fmt_date(start)} and {fmt_date(end)}."
        ),
        amount=total,
        counts_toward_total=True,
        transaction_ids=tuple(r.id for r in fees if r.id),
        details={"count": len(fees)},
    )


def duplicate_leaks(records: Sequence[TxnRecord], start: date, end: date) -> list[Leak]:
    """Possible duplicate charges in start..end (strict rule; see the module docstring)."""
    groups: dict[tuple, list[TxnRecord]] = defaultdict(list)
    for r in _between(records, start, end):
        merchant = normalize_merchant(r.merchant)
        if (
            r.txn_type == TxnType.EXPENSE
            and merchant
            and r.amount >= DUPLICATE_MIN_AMOUNT
            and r.recurring_payment_id is None
        ):
            groups[(r.txn_date, r.account_id, merchant, r.amount, r.payment_mode)].append(r)
    leaks = []
    for (day, _account, merchant, amount, _mode), same in sorted(groups.items(), key=str):
        if len(same) < 2:
            continue
        references = {r.reference for r in same if r.reference}
        extra = len(same) - max(1, len(references))
        if extra <= 0:
            continue  # different references: genuine separate payments
        habit_days = {
            r.txn_date
            for r in records
            if r.txn_type == TxnType.EXPENSE
            and r.amount == amount
            and normalize_merchant(r.merchant) == merchant
            and day - timedelta(days=HABIT_DAYS) <= r.txn_date <= day
        }
        if len(habit_days) >= HABIT_MIN_DAYS:
            continue  # the same amount on 3+ separate days: a habit, not a duplicate
        ordered = sorted(same, key=lambda r: str(r.id))
        shown = ordered[0].merchant or merchant
        possible = quantize_money(amount * extra)
        leaks.append(
            Leak(
                id=f"duplicate:{ordered[0].id}",
                kind="duplicate",
                basis="possible_duplicate_charge",
                title="Possible duplicate charge",
                description=(
                    f"{len(same)} identical {format_inr(amount)} payments to {shown} on "
                    f"{fmt_date(day)} (same account and payment mode). Check your bank statement; "
                    "it may be a genuine repeat purchase."
                ),
                amount=possible,
                counts_toward_total=False,
                transaction_ids=tuple(r.id for r in ordered if r.id),
                details={"count": len(same), "date": day},
            )
        )
    return leaks
