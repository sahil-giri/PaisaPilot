"""Budgets (M2): CRUD, usage, alerts and recommendations. Every query is scoped to the
authenticated user; another user's budget is reported as 404."""

import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_inr, format_money, ratio_to_json
from app.core.time import add_months, month_end, month_start, today_ist
from app.db.financial_scope import financial_select, get_financial_owned
from app.db.scoping import visible_categories_select
from app.engines import budgets as engine
from app.models.budget import Budget
from app.models.category import Category
from app.models.enums import TxnType
from app.schemas.budget import (
    BudgetCounts,
    BudgetCreate,
    BudgetList,
    BudgetOut,
    BudgetRecommendation,
    BudgetRecommendationList,
    BudgetSummary,
    BudgetUpdate,
)
from app.schemas.common import Alert
from app.services.analytics import fetch_records

EARLIEST_MONTH = date(2000, 1, 1)
MAX_MONTHS_AHEAD = 12


def month_label(month: date) -> str:
    return month.strftime("%Y-%m")


MONTH_PATTERN = re.compile(r"\d{4}-\d{2}")


def parse_budget_month(value: str | None, *, today: date | None = None) -> date:
    """ "YYYY-MM" from 2000-01 up to 12 months ahead (budgets may be planned in advance);
    defaults to the current month in India time."""
    current = month_start(today or today_ist())
    if value is None:
        return current
    try:
        if not MONTH_PATTERN.fullmatch(value):
            raise ValueError(value)
        year, month = (int(p) for p in value.split("-"))
        parsed = date(year, month, 1)
    except ValueError:
        raise AppError(422, "INVALID_MONTH", "month must be YYYY-MM") from None
    if parsed < EARLIEST_MONTH or parsed > add_months(current, MAX_MONTHS_AHEAD):
        raise AppError(
            422,
            "INVALID_MONTH",
            f"month must be between 2000-01 and {month_label(add_months(current, 12))}",
        )
    return parsed


def _categories(db: Session, user_id: UUID) -> dict[UUID, Category]:
    return {c.id: c for c in db.scalars(visible_categories_select(user_id))}


def _check_category(categories: dict[UUID, Category], category_id: UUID) -> Category:
    category = categories.get(category_id)
    if category is None:
        raise AppError(404, "CATEGORY_NOT_FOUND", "Category not found")
    if category.kind != TxnType.EXPENSE:
        raise AppError(
            422,
            "CATEGORY_NOT_EXPENSE",
            f"Budgets are for expense categories; '{category.name}' is a "
            f"{category.kind.value} category",
            {"categoryKind": category.kind.value},
        )
    return category


def _not_found() -> AppError:
    return AppError(404, "BUDGET_NOT_FOUND", "Budget not found")


def _rows(db: Session, user_id: UUID, month: date) -> list[Budget]:
    return list(db.scalars(financial_select(Budget, user_id).where(Budget.month == month)))


def _usage(
    db: Session, user_id: UUID, rows: list[Budget], month: date, as_of: date
) -> list[engine.BudgetUsage]:
    lines = [engine.BudgetLine(b.id, b.category_id, b.limit_amount) for b in rows]
    end = min(month_end(month), as_of)
    records = fetch_records(db, user_id, month, end) if lines and month <= end else []
    return engine.evaluate(lines, records, month, as_of)


def _out(usage: engine.BudgetUsage, category: Category, month: date) -> BudgetOut:
    return BudgetOut(
        id=usage.budget_id,
        category_id=usage.category_id,
        category=category.name,
        category_group=category.group,
        is_essential=category.is_essential,
        month=month_label(month),
        limit_amount=usage.limit,
        spent=usage.spent,
        remaining=usage.remaining,
        over_by=usage.over_by,
        utilization=usage.utilization,
        projected_spend=usage.projected_spend,
        status=usage.status,
        transaction_count=usage.transaction_count,
    )


def budget_alert(item: BudgetOut, month: date) -> Alert | None:
    """One alert per budget, the most serious that applies (shared with insights)."""
    label = month.strftime("%b %Y")
    details = {
        "budgetId": str(item.id),
        "categoryId": str(item.category_id),
        "month": item.month,
        "limitAmount": format_money(item.limit_amount),
        "spent": format_money(item.spent),
        "utilization": ratio_to_json(item.utilization),
        "projectedSpend": format_money(item.projected_spend) if item.projected_spend else None,
    }
    if item.status == "exceeded":
        return Alert(
            severity="critical",
            code="BUDGET_EXCEEDED",
            message=(
                f"{item.category}: {format_inr(item.spent)} spent in {label}, "
                f"{format_inr(item.over_by)} over the {format_inr(item.limit_amount)} budget."
            ),
            details=details,
        )
    if item.status != "warning":
        return None
    if item.utilization >= engine.WARNING_UTILIZATION:
        percent = int(item.utilization * 100)
        return Alert(
            severity="warning",
            code="BUDGET_NEAR_LIMIT",
            message=(
                f"{item.category}: {percent}% of the {format_inr(item.limit_amount)} budget used "
                f"in {label} ({format_inr(item.remaining)} left)."
            ),
            details=details,
        )
    return Alert(
        severity="warning",
        code="BUDGET_PROJECTED_OVERSPEND",
        message=(
            f"{item.category}: at this pace about {format_inr(item.projected_spend or Decimal(0))} "
            f"by the end of {label}, over the {format_inr(item.limit_amount)} budget."
        ),
        details=details,
    )


def list_budgets(db: Session, user_id: UUID, month: date, as_of: date | None = None) -> BudgetList:
    as_of = as_of or today_ist()
    rows = _rows(db, user_id, month)
    categories = _categories(db, user_id) if rows else {}
    usages = _usage(db, user_id, rows, month, as_of)
    items = sorted(
        (_out(u, categories[u.category_id], month) for u in usages),
        key=lambda i: (i.category.lower(), str(i.id)),
    )
    t = engine.totals(usages)
    summary = BudgetSummary(
        budget_count=len(items),
        total_limit=t.limit,
        total_spent=t.spent,
        total_remaining=t.remaining,
        total_over_by=t.over_by,
        utilization=t.utilization,
        status=t.status,
        counts=BudgetCounts(**t.counts),
    )
    alerts = [a for i in items if (a := budget_alert(i, month))]
    return BudgetList(
        month=month_label(month),
        as_of=as_of,
        month_phase=engine.month_phase(month, as_of),
        algorithm_version=engine.ALGORITHM_VERSION,
        items=items,
        summary=summary,
        alerts=alerts,
    )


def _one(db: Session, user_id: UUID, budget: Budget, as_of: date) -> BudgetOut:
    category = _categories(db, user_id)[budget.category_id]
    [usage] = _usage(db, user_id, [budget], budget.month, as_of)
    return _out(usage, category, budget.month)


def _duplicate(existing_id: UUID | None) -> AppError:
    return AppError(
        409,
        "BUDGET_ALREADY_EXISTS",
        "A budget for this category and month already exists; update it instead",
        {"budgetId": str(existing_id)} if existing_id else None,
    )


def create_budget(
    db: Session, user_id: UUID, data: BudgetCreate, as_of: date | None = None
) -> BudgetOut:
    as_of = as_of or today_ist()
    month = parse_budget_month(data.month, today=as_of)
    _check_category(_categories(db, user_id), data.category_id)
    existing = next(
        (b for b in _rows(db, user_id, month) if b.category_id == data.category_id), None
    )
    if existing is not None:
        raise _duplicate(existing.id)
    budget = Budget(
        user_id=user_id,
        category_id=data.category_id,
        month=month,
        limit_amount=data.limit_amount,
        is_demo=False,
    )
    db.add(budget)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "uq_budgets_user_category_month" in str(exc.orig):
            raise _duplicate(None) from None  # a concurrent request created it first
        raise AppError(
            409, "DATA_CONFLICT", "The data changed while saving; reload and try again"
        ) from None
    db.refresh(budget)
    return _one(db, user_id, budget, as_of)


def update_budget(
    db: Session, user_id: UUID, budget_id: UUID, data: BudgetUpdate, as_of: date | None = None
) -> BudgetOut:
    budget = get_financial_owned(db, Budget, budget_id, user_id)
    if budget is None:
        raise _not_found()
    budget.limit_amount = data.limit_amount
    db.commit()
    db.refresh(budget)
    return _one(db, user_id, budget, as_of or today_ist())


def delete_budget(db: Session, user_id: UUID, budget_id: UUID) -> None:
    budget = get_financial_owned(db, Budget, budget_id, user_id)
    if budget is None:
        raise _not_found()
    db.delete(budget)
    db.commit()


def recommendations(db: Session, user_id: UUID, month: date) -> BudgetRecommendationList:
    first = add_months(month, -engine.RECOMMENDATION_MONTHS)
    records = fetch_records(db, user_id, first, month_end(add_months(month, -1)))
    categories = _categories(db, user_id)
    current = {b.category_id: b.limit_amount for b in _rows(db, user_id, month)}
    expense = {cid: c for cid, c in categories.items() if c.kind == TxnType.EXPENSE}
    recs = engine.recommend(
        records,
        month,
        {cid: c.is_essential for cid, c in expense.items()},
        extra_categories=current.keys(),
    )
    items = [
        BudgetRecommendation(
            category_id=r.category_id,
            category=expense[r.category_id].name,
            is_essential=expense[r.category_id].is_essential,
            months_of_history=r.months_of_history,
            median_monthly_spend=r.median_monthly_spend,
            recommended_limit=r.recommended_limit,
            basis=r.basis,
            current_limit=current.get(r.category_id),
        )
        for r in recs
        if r.category_id in expense
    ]
    items.sort(key=lambda i: (-(i.median_monthly_spend or 0), i.category.lower()))
    return BudgetRecommendationList(
        month=month_label(month),
        based_on_months=[month_label(add_months(month, -i)) for i in (3, 2, 1)],
        items=items,
    )
