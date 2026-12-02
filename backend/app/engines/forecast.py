"""Forecasting (M4): monthly forecasts, confidence, backtested accuracy, liquid balances and a
daily cash-flow projection. Pure and deterministic; every amount is Decimal.

Method (per forecast month):
- **Recurring flows**: every active tracked recurring payment (M1) contributes its amount on
  each due date that falls in the month (income, expense or investment).
- **Variable flows**: for the history months (the last 3 full months with any activity), the
  monthly totals of transactions that are NOT recurring, per type; the forecast uses their
  median. A transaction counts as recurring when it is linked to a tracked payment, or matches
  one strictly (same type, merchant and account, amount within 15%), so recurring payments
  are never counted twice. Transfers are excluded throughout.
- income = recurring income + variable income; expenses = recurring + variable expenses;
  investments likewise; netSurplus = income - expenses (before investments, as on the
  dashboard); cashAfterInvestments = netSurplus - investments.

Confidence describes how much data the forecast had (not its accuracy), from 3 checks:
at least 3 history months; recurring payments cover >= 40% of last month's expenses; income is
regular (tracked recurring income, or monthly income varying by <= 10%). high = 3, medium = 2,
low = 0-1. Accuracy is measured separately by backtesting the last (up to) 3 full months.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from app.core.money import quantize_money
from app.core.time import add_months, month_end, month_start
from app.engines import schedule, stats
from app.engines.analytics import TxnRecord
from app.engines.recurring import TrackedPayment, _strict_match
from app.models.enums import AccountType, TxnType

ALGORITHM_VERSION = "forecast-1.0"
ZERO = Decimal("0.00")
HISTORY_MONTHS = 3
BACKTEST_MONTHS = 3
MIN_BACKTEST_MONTHS = 2
RECURRING_COVERAGE_TARGET = Decimal("0.40")
INCOME_CV_TARGET = Decimal("0.10")
STALE_AFTER_DAYS = 30
LIQUID_TYPES = frozenset(
    {AccountType.SAVINGS, AccountType.CURRENT, AccountType.WALLET, AccountType.CASH}
)
DEFAULT_THRESHOLD_FLOOR = Decimal("5000.00")
DEFAULT_THRESHOLD_SHARE = Decimal("0.25")
FLOW_TYPES = (TxnType.INCOME, TxnType.EXPENSE, TxnType.INVESTMENT)

ConfidenceLevel = Literal["high", "medium", "low"]


@dataclass(frozen=True)
class Flows:
    income: Decimal = ZERO
    expenses: Decimal = ZERO
    investments: Decimal = ZERO

    def __add__(self, other: "Flows") -> "Flows":
        return Flows(
            self.income + other.income,
            self.expenses + other.expenses,
            self.investments + other.investments,
        )

    @property
    def net(self) -> Decimal:  # cash in minus cash out
        return self.income - self.expenses - self.investments


def _flows(by_type: dict[TxnType, Decimal]) -> Flows:
    return Flows(
        quantize_money(by_type.get(TxnType.INCOME, ZERO)),
        quantize_money(by_type.get(TxnType.EXPENSE, ZERO)),
        quantize_money(by_type.get(TxnType.INVESTMENT, ZERO)),
    )


# ---------- history -------------------------------------------------------------------------------


def is_recurring(record: TxnRecord, tracked: Sequence[TrackedPayment]) -> bool:
    if record.recurring_payment_id is not None:
        return True
    return any(p.is_active and _strict_match(record, p) for p in tracked)


def active_months(records: Iterable[TxnRecord], months: Sequence[date]) -> list[date]:
    """The months (of `months`) in which the user recorded any transaction."""
    seen = {month_start(r.txn_date) for r in records}
    return [m for m in months if m in seen]


def month_totals(
    records: Iterable[TxnRecord],
    month: date,
    tracked: Sequence[TrackedPayment],
    *,
    variable_only: bool,
) -> Flows:
    totals: dict[TxnType, Decimal] = {}
    end = month_end(month)
    for r in records:
        if month <= r.txn_date <= end and r.txn_type in FLOW_TYPES:
            if variable_only and is_recurring(r, tracked):
                continue
            totals[r.txn_type] = totals.get(r.txn_type, ZERO) + r.amount
    return _flows(totals)


def variable_baseline(
    records: Sequence[TxnRecord], history: Sequence[date], tracked: Sequence[TrackedPayment]
) -> Flows:
    """Median monthly non-recurring flows over the history months (zero without history)."""
    if not history:
        return Flows()
    per_month = [month_totals(records, m, tracked, variable_only=True) for m in history]
    return Flows(
        quantize_money(stats.median([f.income for f in per_month])),
        quantize_money(stats.median([f.expenses for f in per_month])),
        quantize_money(stats.median([f.investments for f in per_month])),
    )


def recurring_flows(tracked: Sequence[TrackedPayment], start: date, end: date) -> Flows:
    totals: dict[TxnType, Decimal] = {}
    for p in tracked:
        if not p.is_active or p.txn_type not in FLOW_TYPES:
            continue
        dues = schedule.occurrences(
            p.frequency, p.start_date, p.day_of_month, start, end, p.end_date
        )
        totals[p.txn_type] = totals.get(p.txn_type, ZERO) + p.amount * len(dues)
    return _flows(totals)


# ---------- monthly forecast ----------------------------------------------------------------------


@dataclass(frozen=True)
class MonthForecast:
    month: date
    recurring: Flows
    variable: Flows

    @property
    def total(self) -> Flows:
        return self.recurring + self.variable

    @property
    def net_surplus(self) -> Decimal:
        return quantize_money(self.total.income - self.total.expenses)

    @property
    def cash_after_investments(self) -> Decimal:
        return quantize_money(self.total.net)


def history_months(as_of: date, count: int = HISTORY_MONTHS) -> list[date]:
    """The `count` full calendar months before as_of's month, oldest first."""
    current = month_start(as_of)
    return [add_months(current, -i) for i in range(count, 0, -1)]


def forecast_months(
    records: Sequence[TxnRecord], tracked: Sequence[TrackedPayment], as_of: date, months: int
) -> tuple[list[date], list[MonthForecast]]:
    """Forecasts for the `months` calendar months after as_of's month. Returns the history
    months used (those with activity among the last 3 full months) and the forecasts."""
    history = active_months(records, history_months(as_of))
    baseline = variable_baseline(records, history, tracked)
    out = []
    for i in range(1, months + 1):
        m = add_months(month_start(as_of), i)
        out.append(MonthForecast(m, recurring_flows(tracked, m, month_end(m)), baseline))
    return history, out


# ---------- confidence and accuracy ---------------------------------------------------------------


@dataclass(frozen=True)
class Check:
    code: str
    met: bool
    message: str


@dataclass(frozen=True)
class Confidence:
    level: ConfidenceLevel
    checks: list[Check]


def confidence(
    records: Sequence[TxnRecord],
    tracked: Sequence[TrackedPayment],
    as_of: date,
    history: Sequence[date],
) -> Confidence:
    checks = [
        Check(
            "history_months",
            len(history) >= HISTORY_MONTHS,
            f"{len(history)} of the last {HISTORY_MONTHS} full months have transactions "
            f"(needs {HISTORY_MONTHS}).",
        )
    ]
    last = add_months(month_start(as_of), -1)
    total = month_totals(records, last, tracked, variable_only=False).expenses
    fixed = total - month_totals(records, last, tracked, variable_only=True).expenses
    share = stats.safe_ratio(fixed, total)
    checks.append(
        Check(
            "recurring_coverage",
            share is not None and share >= RECURRING_COVERAGE_TARGET,
            f"Recurring payments covered {int((share or 0) * 100)}% of last month's expenses "
            f"(needs 40%)."
            if share is not None
            else "No expenses last month to compare.",
        )
    )
    income_tracked = any(p.is_active and p.txn_type == TxnType.INCOME for p in tracked)
    incomes = [month_totals(records, m, tracked, variable_only=False).income for m in history]
    cv = stats.coefficient_of_variation(incomes) if len(incomes) >= 2 else None
    regular = income_tracked or (cv is not None and cv <= INCOME_CV_TARGET)
    if income_tracked:
        message = "Income is tracked as a recurring payment."
    elif cv is not None:
        message = (
            f"Monthly income varied by {int(cv * 100)}% (needs 10% or less, or tracked salary)."
        )
    else:
        message = "Not enough months of income to judge regularity."
    checks.append(Check("regular_income", regular, message))
    met = sum(c.met for c in checks)
    level: ConfidenceLevel = "high" if met == 3 else "medium" if met == 2 else "low"
    return Confidence(level, checks)


@dataclass(frozen=True)
class BacktestMonth:
    month: date
    actual: Decimal
    forecast: Decimal
    absolute_error: Decimal
    percentage_error: Decimal | None


@dataclass(frozen=True)
class Accuracy:
    months: list[BacktestMonth]
    expenses_wape: Decimal | None
    reason: str | None  # why expenses_wape is null


def backtest(
    records: Sequence[TxnRecord], tracked: Sequence[TrackedPayment], as_of: date
) -> Accuracy | None:
    """Forecast each of the last (up to) 3 full months using only data from before it, and
    compare expenses with what happened. None when fewer than 2 months can be evaluated
    (each needs at least 2 earlier months with activity). Uses the recurring payments as they
    are set up today, so it may slightly overstate accuracy."""
    evaluated = []
    for month in history_months(as_of, BACKTEST_MONTHS):
        before = [r for r in records if r.txn_date < month]
        history = active_months(before, history_months(month))
        if len(history) < 2 or month not in active_months(records, [month]):
            continue
        predicted = (
            recurring_flows(tracked, month, month_end(month))
            + variable_baseline(before, history, tracked)
        ).expenses
        actual = month_totals(records, month, tracked, variable_only=False).expenses
        error = quantize_money(abs(predicted - actual))
        evaluated.append(
            BacktestMonth(month, actual, predicted, error, stats.safe_ratio(error, actual))
        )
    if len(evaluated) < MIN_BACKTEST_MONTHS:
        return None
    total_actual = sum((m.actual for m in evaluated), ZERO)
    if total_actual == 0:
        return Accuracy(evaluated, None, "no_actual_expenses")
    wape = stats.safe_ratio(sum((m.absolute_error for m in evaluated), ZERO), total_actual)
    return Accuracy(evaluated, wape, None)


# ---------- balances ------------------------------------------------------------------------------


@dataclass(frozen=True)
class AccountSnapshot:
    id: UUID
    name: str
    account_type: AccountType
    current_balance: Decimal | None
    balance_as_of: date | None
    is_active: bool = True


@dataclass(frozen=True)
class AccountBalance:
    account_id: UUID
    name: str
    entered_balance: Decimal
    balance_as_of: date
    balance_today: Decimal
    is_stale: bool  # entered more than 30 days ago


@dataclass(frozen=True)
class LiquidBalance:
    total: Decimal | None  # None when no liquid account has a balance
    accounts: list[AccountBalance]
    accounts_without_balance: list[str]
    unassigned_transaction_count: int
    stale_count: int


def liquid_balance(
    accounts: Sequence[AccountSnapshot], records: Sequence[TxnRecord], as_of: date
) -> LiquidBalance:
    """Today's cash across liquid accounts (savings, current, wallet, cash) with a balance.
    Each account catches up on its own transactions dated after its own `balance_as_of`
    (income adds; expenses, investments and transfers recorded on it subtract). Credit cards
    and loans are excluded. Transactions without an account since the oldest balance date are
    counted (not guessed) as unassigned."""
    liquid = [a for a in accounts if a.is_active and a.account_type in LIQUID_TYPES]
    with_balance = [a for a in liquid if a.current_balance is not None and a.balance_as_of]
    out = []
    for a in with_balance:
        balance = a.current_balance
        for r in records:
            if r.account_id == a.id and a.balance_as_of < r.txn_date <= as_of:
                balance += r.amount if r.txn_type == TxnType.INCOME else -r.amount
        out.append(
            AccountBalance(
                a.id,
                a.name,
                a.current_balance,
                a.balance_as_of,
                quantize_money(balance),
                (as_of - a.balance_as_of).days > STALE_AFTER_DAYS,
            )
        )
    oldest = min((a.balance_as_of for a in with_balance), default=None)
    unassigned = (
        sum(1 for r in records if r.account_id is None and oldest < r.txn_date <= as_of)
        if oldest
        else 0
    )
    return LiquidBalance(
        total=quantize_money(sum((b.balance_today for b in out), ZERO)) if out else None,
        accounts=out,
        accounts_without_balance=sorted(a.name for a in liquid if a not in with_balance),
        unassigned_transaction_count=unassigned,
        stale_count=sum(b.is_stale for b in out),
    )


# ---------- daily cash-flow projection ------------------------------------------------------------


@dataclass(frozen=True)
class Day:
    day: date
    inflow: Decimal
    outflow: Decimal
    balance: Decimal


@dataclass
class Projection:
    days: list[Day] = field(default_factory=list)

    @property
    def minimum(self) -> Day | None:
        return min(self.days, key=lambda d: (d.balance, d.day), default=None)

    def first_below(self, threshold: Decimal) -> Day | None:
        return next((d for d in self.days if d.balance < threshold), None)


def default_threshold(average_monthly_expenses: Decimal) -> Decimal:
    """max(Rs 5,000, 25% of average monthly expenses)."""
    return max(
        DEFAULT_THRESHOLD_FLOOR, quantize_money(average_monthly_expenses * DEFAULT_THRESHOLD_SHARE)
    )


def _per_day(monthly: Decimal, d: date) -> Decimal:
    days = (month_end(d) - month_start(d)).days + 1
    return (monthly / days).quantize(Decimal("0.01"), ROUND_HALF_UP)


@dataclass(frozen=True)
class DailyFlows:
    day: date
    flows: Flows


def daily_flows(
    tracked: Sequence[TrackedPayment],
    baseline: Flows,
    first_day: date,
    last_day: date,
) -> Iterable[DailyFlows]:
    """Scheduled flows plus each separately rounded daily variable amount."""
    dues: dict[date, list[TrackedPayment]] = {}
    for p in tracked:
        if p.is_active and p.txn_type in FLOW_TYPES:
            for d in schedule.occurrences(
                p.frequency, p.start_date, p.day_of_month, first_day, last_day, p.end_date
            ):
                dues.setdefault(d, []).append(p)
    d = first_day
    while d <= last_day:
        amounts = {
            TxnType.INCOME: _per_day(baseline.income, d),
            TxnType.EXPENSE: _per_day(baseline.expenses, d),
            TxnType.INVESTMENT: _per_day(baseline.investments, d),
        }
        for p in dues.get(d, []):
            amounts[p.txn_type] += p.amount
        yield DailyFlows(
            d, Flows(amounts[TxnType.INCOME], amounts[TxnType.EXPENSE], amounts[TxnType.INVESTMENT])
        )
        d += timedelta(days=1)


def project_flows(start_balance: Decimal, flows: Iterable[DailyFlows]) -> Projection:
    balance, out = start_balance, Projection()
    for day in flows:
        inflow = day.flows.income
        outflow = day.flows.expenses + day.flows.investments
        balance = balance + inflow - outflow
        out.days.append(
            Day(day.day, quantize_money(inflow), quantize_money(outflow), quantize_money(balance))
        )
    return out


def project(
    start_balance: Decimal,
    tracked: Sequence[TrackedPayment],
    baseline: Flows,
    first_day: date,
    last_day: date,
) -> Projection:
    return project_flows(start_balance, daily_flows(tracked, baseline, first_day, last_day))
