"""Financial health score (M5): 0-100 from six explained factors. Pure and deterministic.

Factors (weight out of 100: value -> score 0-100):
- savings_rate (25): (income - expenses) / income over the last 3 active months;
  score = value / 30%, capped to 0-100.
- emergency_fund (20): cash / average monthly essential spending, in months;
  score = months / target months (profile, default 6), capped.
- emi_burden (20): average monthly EMI / average monthly income; 100 at <= 20%, 0 at >= 50%.
- budget_adherence (15): share of last month's budgets kept; score = value x 100.
- spending_stability (10): coefficient of variation of monthly expenses over 3-6 months;
  100 at <= 10%, 0 at >= 40%.
- investment_consistency (10): months with an investment / months (3-6); value x 100.

Missing factors are left out and the weights of the rest re-balanced:
score = sum(weight x factor score) / sum(weights present), rounded half-up. With fewer than
3 factors there is no score. Bands: 80+ strong, 60-79 steady, 40-59 fragile, below 40 critical.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal
from uuid import UUID

from app.core.money import format_inr, quantize_money, quantize_ratio
from app.core.time import add_months, month_end, month_start
from app.engines import stats
from app.engines.analytics import TxnRecord
from app.models.enums import TxnType

FORMULA_VERSION = "health-1.0"
DISCLAIMER = (
    "An educational summary of your recorded finances, not financial advice. It only knows "
    "what you have entered."
)
MIN_FACTORS = 3
RECOMMEND_BELOW = 70
SAVINGS_TARGET = Decimal("0.30")
EMI_FULL, EMI_ZERO = Decimal("0.20"), Decimal("0.50")
CV_FULL, CV_ZERO = Decimal("0.10"), Decimal("0.40")
DEFAULT_TARGET_MONTHS = 6
HUNDRED = Decimal(100)
ZERO = Decimal("0.00")

FactorId = Literal[
    "savings_rate",
    "emergency_fund",
    "emi_burden",
    "budget_adherence",
    "spending_stability",
    "investment_consistency",
]
Band = Literal["strong", "steady", "fragile", "critical"]
WEIGHTS: dict[str, int] = {
    "savings_rate": 25,
    "emergency_fund": 20,
    "emi_burden": 20,
    "budget_adherence": 15,
    "spending_stability": 10,
    "investment_consistency": 10,
}
LABELS = {
    "savings_rate": "Savings rate",
    "emergency_fund": "Emergency fund",
    "emi_burden": "EMI burden",
    "budget_adherence": "Budget discipline",
    "spending_stability": "Spending stability",
    "investment_consistency": "Investment consistency",
}
EMI_NOTE = (
    "This measures your monthly EMI payments against your income. PaisaPilot doesn't yet know "
    "your outstanding loan balances, so it can't judge your total debt."
)


@dataclass(frozen=True)
class HealthInputs:
    records: Sequence[TxnRecord]  # at least the 6 full months before as_of's month
    essential_categories: frozenset[UUID]
    emi_category: UUID
    cash: Decimal | None  # liquid balance today (M4), None if no balances
    emergency_goal_amount: Decimal | None  # active emergency-fund goals, the fallback for cash
    target_months: int
    budgets: Callable[[date], Sequence[tuple[Decimal, Decimal]]]  # month -> (limit, spent)


@dataclass(frozen=True)
class Factor:
    id: str
    label: str
    weight: int
    score: int | None  # 0-100; None when missing
    value: Decimal | None  # ratio, or months of cover for emergency_fund
    target: str
    note: str
    recommendation: str | None
    missing_reason: str | None

    @property
    def available(self) -> bool:
        return self.score is not None


@dataclass(frozen=True)
class HealthResult:
    as_of: date
    score: int | None
    band: Band | None
    change_from_last_month: int | None
    factors: list[Factor]

    @property
    def missing(self) -> list[str]:
        return [f.id for f in self.factors if not f.available]

    def contribution(self, factor: Factor) -> Decimal | None:
        """Points this factor adds to the score (1 decimal)."""
        present = sum(f.weight for f in self.factors if f.available)
        if factor.score is None or self.score is None or present == 0:
            return None
        return (Decimal(factor.weight * factor.score) / present).quantize(
            Decimal("0.1"), ROUND_HALF_UP
        )


def _int(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), ROUND_HALF_UP))


def _pct(value: Decimal) -> str:
    return f"{(value * 100).quantize(Decimal('0.1'), ROUND_HALF_UP)}%"


def band(score: int) -> Band:
    return (
        "strong"
        if score >= 80
        else "steady"
        if score >= 60
        else "fragile"
        if score >= 40
        else "critical"
    )


def combine(factors: Sequence[Factor]) -> int | None:
    present = [f for f in factors if f.available]
    if len(present) < MIN_FACTORS:
        return None
    total = sum(Decimal(f.weight * f.score) for f in present)
    return _int(total / sum(f.weight for f in present))


# ---------- monthly figures -----------------------------------------------------------------------


@dataclass(frozen=True)
class Month:
    month: date
    income: Decimal
    expenses: Decimal
    investments: Decimal
    essential: Decimal
    emi: Decimal


def months_with_activity(inputs: HealthInputs, as_of: date, count: int) -> list[Month]:
    """Up to `count` full months before as_of's month in which anything was recorded."""
    current = month_start(as_of)
    out = []
    for i in range(count, 0, -1):
        m = add_months(current, -i)
        rows = [r for r in inputs.records if m <= r.txn_date <= month_end(m)]
        if not rows:
            continue

        def total(kind, rows=rows, pred=None):
            return quantize_money(
                sum(
                    (r.amount for r in rows if r.txn_type == kind and (pred is None or pred(r))),
                    ZERO,
                )
            )

        out.append(
            Month(
                m,
                total(TxnType.INCOME),
                total(TxnType.EXPENSE),
                total(TxnType.INVESTMENT),
                total(TxnType.EXPENSE, pred=lambda r: r.category_id in inputs.essential_categories),
                total(TxnType.EXPENSE, pred=lambda r: r.category_id == inputs.emi_category),
            )
        )
    return out


# ---------- the six factors -----------------------------------------------------------------------


def _factor(fid, score, value, target, note, recommendation=None, missing=None) -> Factor:
    return Factor(
        fid,
        LABELS[fid],
        WEIGHTS[fid],
        score,
        value,
        target,
        note,
        recommendation if score is None or score < RECOMMEND_BELOW else None,
        missing,
    )


def savings_rate(recent: Sequence[Month]) -> Factor:
    target = "30% of income or more"
    income = sum((m.income for m in recent), ZERO)
    if not recent or income <= 0:
        return _factor(
            "savings_rate",
            None,
            None,
            target,
            "No income recorded in the last 3 months.",
            "Record your income (e.g. salary) so your savings rate can be measured.",
            "no_income",
        )
    value = quantize_ratio((income - sum((m.expenses for m in recent), ZERO)) / income)
    score = _int(stats.clamp(value / SAVINGS_TARGET) * HUNDRED)
    return _factor(
        "savings_rate",
        score,
        value,
        target,
        f"You kept {_pct(value)} of your income over the last {len(recent)} months after "
        "expenses (investments count as savings).",
        "Aim to keep at least 20-30% of income: review your biggest discretionary categories "
        "in Spending insights.",
    )


def emergency_fund(recent: Sequence[Month], inputs: HealthInputs) -> Factor:
    target_months = inputs.target_months
    target = f"{target_months} months of essential spending"
    essential = (sum((m.essential for m in recent), ZERO) / len(recent)) if recent else ZERO
    cash, source = inputs.cash, "your account balances"
    if cash is None:
        cash, source = inputs.emergency_goal_amount, "your emergency-fund goal"
    if cash is None:
        return _factor(
            "emergency_fund",
            None,
            None,
            target,
            "No account balance or emergency-fund goal to measure.",
            "Add a current balance to your savings account (or an emergency-fund goal).",
            "no_balance",
        )
    if essential <= 0:
        return _factor(
            "emergency_fund",
            None,
            None,
            target,
            "No essential spending recorded in the last 3 months to compare with.",
            "Record essential expenses (rent, groceries, bills) to measure your cover.",
            "no_essential_spending",
        )
    months = (max(cash, ZERO) / essential).quantize(Decimal("0.1"), ROUND_HALF_UP)
    score = _int(stats.clamp(months / target_months) * HUNDRED)
    goal_amount = quantize_money(essential * target_months)
    return _factor(
        "emergency_fund",
        score,
        months,
        target,
        f"{format_inr(quantize_money(cash))} from {source} covers about {months} months of your "
        f"average essential spending of {format_inr(quantize_money(essential))} a month.",
        f"Build cash to cover {target_months} months of essential spending (about "
        f"{format_inr(goal_amount)}); you have about {months} months.",
    )


def emi_burden(recent: Sequence[Month]) -> Factor:
    target = "EMIs at most 20% of income"
    income = sum((m.income for m in recent), ZERO)
    if not recent or income <= 0:
        return _factor(
            "emi_burden",
            None,
            None,
            target,
            EMI_NOTE,
            "Record your income so your EMI burden can be measured.",
            "no_income",
        )
    value = quantize_ratio(sum((m.emi for m in recent), ZERO) / income)
    score = _int(stats.linear_score(value, EMI_ZERO, EMI_FULL) * HUNDRED)
    return _factor(
        "emi_burden",
        score,
        value,
        target,
        f"EMIs took {_pct(value)} of your income over the last {len(recent)} months. {EMI_NOTE}",
        f"EMIs take {_pct(value)} of income: avoid new loans and consider prepaying the costliest "
        "one when you can.",
    )


def budget_adherence(budgets: Sequence[tuple[Decimal, Decimal]], month: date) -> Factor:
    target = "every budget kept"
    label = month.strftime("%b %Y")
    if not budgets:
        return _factor(
            "budget_adherence",
            None,
            None,
            target,
            f"No budgets were set for {label}.",
            "Set monthly budgets for your main spending categories.",
            "no_budgets",
        )
    kept = sum(1 for limit, spent in budgets if spent <= limit)
    value = quantize_ratio(Decimal(kept) / len(budgets))
    return _factor(
        "budget_adherence",
        _int(value * HUNDRED),
        value,
        target,
        f"You kept {kept} of {len(budgets)} budgets in {label}.",
        f"{len(budgets) - kept} of {len(budgets)} budgets were exceeded in {label}: adjust the "
        "limits using the recommendations, or cut back in those categories.",
    )


def spending_stability(history: Sequence[Month]) -> Factor:
    target = "monthly spending varying by 10% or less"
    cv = (
        stats.coefficient_of_variation([m.expenses for m in history]) if len(history) >= 3 else None
    )
    if cv is None:
        return _factor(
            "spending_stability",
            None,
            None,
            target,
            "Needs at least 3 months of spending history.",
            "Keep recording transactions; this is measured after 3 months.",
            "insufficient_history",
        )
    value = quantize_ratio(cv)
    score = _int(stats.linear_score(value, CV_ZERO, CV_FULL) * HUNDRED)
    return _factor(
        "spending_stability",
        score,
        value,
        target,
        f"Your monthly spending varied by {_pct(value)} over the last {len(history)} months.",
        "Your monthly spending varies a lot: plan large purchases and keep a buffer for "
        "irregular bills.",
    )


def investment_consistency(history: Sequence[Month]) -> Factor:
    target = "an investment every month"
    if len(history) < 3:
        return _factor(
            "investment_consistency",
            None,
            None,
            target,
            "Needs at least 3 months of history.",
            "Keep recording transactions; this is measured after 3 months.",
            "insufficient_history",
        )
    invested = sum(1 for m in history if m.investments > 0)
    value = quantize_ratio(Decimal(invested) / len(history))
    return _factor(
        "investment_consistency",
        _int(value * HUNDRED),
        value,
        target,
        f"You invested in {invested} of the last {len(history)} months.",
        "Invest something every month, for example a SIP on salary day, to build the habit.",
    )


def factors_as_of(inputs: HealthInputs, as_of: date, *, with_emergency_fund: bool) -> list[Factor]:
    recent = months_with_activity(inputs, as_of, 3)
    history = months_with_activity(inputs, as_of, 6)
    last_month = add_months(month_start(as_of), -1)
    out = [savings_rate(recent)]
    if with_emergency_fund:
        out.append(emergency_fund(recent, inputs))
    out += [
        emi_burden(recent),
        budget_adherence(inputs.budgets(last_month), last_month),
        spending_stability(history),
        investment_consistency(history),
    ]
    return out


def health(inputs: HealthInputs, as_of: date) -> HealthResult:
    """The score today, and the change since last month. The change compares like with like:
    both scores are recalculated without the emergency-fund factor (past balances are not
    known), and it is null if either has fewer than 3 factors."""
    factors = factors_as_of(inputs, as_of, with_emergency_fund=True)
    score = combine(factors)
    now = combine([f for f in factors if f.id != "emergency_fund"])
    then = combine(
        factors_as_of(
            inputs, month_end(add_months(month_start(as_of), -1)), with_emergency_fund=False
        )
    )
    change = now - then if now is not None and then is not None and score is not None else None
    return HealthResult(as_of, score, band(score) if score is not None else None, change, factors)


def by_id(result: HealthResult) -> Mapping[str, Factor]:
    return {f.id: f for f in result.factors}
