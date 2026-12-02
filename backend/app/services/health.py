"""Financial health score (M5): loads the user's data (shared loader from the forecast
service, plus budgets, essential categories and goals) and runs engines/health.py."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.time import add_months, month_end, month_start, today_ist
from app.db.financial_scope import financial_select
from app.db.scoping import visible_categories_select
from app.engines import budgets as budget_engine
from app.engines import forecast as forecast_engine
from app.engines import health as engine
from app.models.budget import Budget
from app.models.enums import GoalStatus, GoalType
from app.models.goal import FinancialGoal
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.schemas.health import HealthFactorOut, HealthScoreResponse
from app.services.forecast import load_finance

EMI_CATEGORY = SYSTEM_CATEGORIES_BY_SLUG["loan_emi"].id
HEALTH_LEDGER_MONTHS = 7  # 6 months of history for last month's score too


def _budget_rows(db: Session, user_id: UUID, as_of: date) -> list[Budget]:
    """Budgets of the two months before as_of's month (for today's and last month's score)."""
    first = add_months(month_start(as_of), -2)
    stmt = financial_select(Budget, user_id).where(
        Budget.month >= first, Budget.month < month_start(as_of)
    )
    return list(db.scalars(stmt))


def _essential_categories(db: Session, user_id: UUID) -> frozenset[UUID]:
    return frozenset(c.id for c in db.scalars(visible_categories_select(user_id)) if c.is_essential)


def _emergency_goals(db: Session, user_id: UUID) -> list[FinancialGoal]:
    return [
        g
        for g in db.scalars(financial_select(FinancialGoal, user_id))
        if g.goal_type == GoalType.EMERGENCY_FUND and g.status == GoalStatus.ACTIVE
    ]


def _budget_lookup(rows: list[Budget], records):
    def lookup(month: date) -> list[tuple[Decimal, Decimal]]:
        spend = budget_engine.spend_by_category(records, month, month_end(month))
        return [
            (b.limit_amount, spend.get(b.category_id, (Decimal("0.00"), 0))[0])
            for b in rows
            if b.month == month
        ]

    return lookup


def health_score(db: Session, user_id: UUID, as_of: date | None = None) -> HealthScoreResponse:
    data = load_finance(db, user_id, as_of or today_ist(), months=HEALTH_LEDGER_MONTHS)
    essential = _essential_categories(db, user_id)
    goals = _emergency_goals(db, user_id)
    cash = forecast_engine.liquid_balance(data.accounts, data.records, data.as_of).total
    target = (
        data.profile.emergency_fund_target_months
        if data.profile is not None
        else engine.DEFAULT_TARGET_MONTHS
    )
    inputs = engine.HealthInputs(
        records=data.records,
        essential_categories=essential,
        emi_category=EMI_CATEGORY,
        cash=cash,
        emergency_goal_amount=sum((g.current_amount for g in goals), Decimal(0)) if goals else None,
        target_months=target,
        budgets=_budget_lookup(_budget_rows(db, user_id, data.as_of), data.records),
    )
    result = engine.health(inputs, data.as_of)
    return to_response(result)


def to_response(result: engine.HealthResult) -> HealthScoreResponse:
    available = [f for f in result.factors if f.available]
    if result.score is None:
        explanation = (
            f"Not enough data for a score: {len(available)} of 6 factors could be measured "
            f"(at least {engine.MIN_FACTORS} are needed). See each factor for what to add."
        )
    else:
        best = max(available, key=lambda f: (f.score, f.weight))
        worst = min(available, key=lambda f: (f.score, -f.weight))
        explanation = (
            f"{result.score}/100 ({result.band}) from {len(available)} of 6 factors, weighted "
            f"and re-balanced over the factors available. Strongest: {best.label} "
            f"({best.score}). Weakest: {worst.label} ({worst.score})."
        )
    ranked = sorted(
        (f for f in result.factors if f.recommendation),
        key=lambda f: (f.score if f.score is not None else -1, -f.weight),
    )
    return HealthScoreResponse(
        as_of=result.as_of,
        formula_version=engine.FORMULA_VERSION,
        score=result.score,
        band=result.band,
        change_from_last_month=result.change_from_last_month,
        factors_available=len(available),
        missing_factors=result.missing,
        explanation=explanation,
        recommendations=[f.recommendation for f in ranked][:3],
        factors=[
            HealthFactorOut(
                id=f.id,
                label=f.label,
                weight=f.weight,
                available=f.available,
                score=f.score,
                contribution=result.contribution(f),
                value=f.value,
                value_unit="months" if f.id == "emergency_fund" else "ratio",
                target=f.target,
                note=f.note,
                recommendation=f.recommendation,
                missing_reason=f.missing_reason,
            )
            for f in result.factors
        ],
        disclaimer=engine.DISCLAIMER,
    )
