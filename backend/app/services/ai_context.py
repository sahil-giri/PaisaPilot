"""Allowlisted, owner-scoped facts. Free-form financial record text never leaves the app."""

from datetime import date
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_money
from app.core.time import month_start, today_ist
from app.db.financial_scope import has_real_finance
from app.engines.analytics import category_breakdown, compute_totals
from app.models.enums import TxnType
from app.models.system_categories import SYSTEM_CATEGORIES
from app.schemas.ai import ChatRequest
from app.services import (
    analytics,
    budgets,
    forecast,
    health,
    insights,
    recurring,
    reference_data,
    simulations,
)

_SYSTEM_CATEGORY_NAMES = {category.id: category.name for category in SYSTEM_CATEGORIES}


def fields(model: BaseModel, *keys: str) -> dict:
    return model.model_dump(mode="json", by_alias=False, include=set(keys))


def _spending(db: Session, user_id: UUID, body: ChatRequest, as_of: date) -> dict:
    start, end = analytics.resolve_period(body.date_from, body.date_to or as_of)
    records = analytics.fetch_records(db, user_id, start, end)
    totals = compute_totals(records)
    lookup = analytics.category_lookup(db, user_id)
    # Use only application-defined category names, never custom labels.
    categories = category_breakdown(records, TxnType.EXPENSE, lookup)
    return {
        "date_from": str(start),
        "date_to": str(end),
        "transaction_count": len(records),
        "income": format_money(totals.income),
        "expenses": format_money(totals.expenses),
        "investments": format_money(totals.investments),
        "net_savings": format_money(totals.net_savings),
        "net_cash_flow": format_money(totals.net_cash_flow),
        "largest_expense_categories": [
            {
                "category": _SYSTEM_CATEGORY_NAMES.get(item.category_id, "Uncategorised or custom"),
                "total": format_money(item.total),
            }
            for item in categories[:8]
        ],
    }


def _accounts(db: Session, user_id: UUID, as_of: date) -> dict:
    accounts = reference_data.list_accounts(db, user_id)
    snapshots = [
        {
            "account_type": account.account_type.value,
            "entered_balance": format_money(account.current_balance),
            "balance_as_of": str(account.balance_as_of),
            "is_stale": (as_of - account.balance_as_of).days > 30,
        }
        for account in accounts
        if account.current_balance is not None
        and account.balance_as_of is not None
        and account.balance_as_of <= as_of
    ]
    return {
        "account_count": len(accounts),
        "usable_snapshot_count": len(snapshots),
        "user_entered_snapshots": snapshots[:12],
    }


def _budgets(db: Session, user_id: UUID, as_of: date) -> dict:
    result = budgets.list_budgets(db, user_id, month_start(as_of), as_of)
    recommendations = budgets.recommendations(db, user_id, month_start(as_of))
    return {
        "month": result.month,
        "summary": result.summary.model_dump(mode="json", by_alias=False),
        "items": [
            fields(item, "is_essential", "limit_amount", "spent", "remaining", "over_by", "status")
            for item in result.items[:12]
        ],
        "recommendations": [
            fields(item, "is_essential", "recommended_limit", "median_monthly_spend", "basis")
            for item in recommendations.items[:8]
        ],
    }


def _recurring(db: Session, user_id: UUID, as_of: date) -> dict:
    result = recurring.upcoming(db, user_id, 30, as_of)
    return {
        **fields(result, "as_of", "days", "total_due"),
        "bill_count": len(result.items),
        "bills": [
            fields(item, "kind", "txn_type", "due_date", "amount", "amount_is_estimate", "status")
            for item in result.items[:12]
        ],
    }


def _leaks(db: Session, user_id: UUID, as_of: date) -> dict:
    result = insights.leaks(db, user_id, month_start(as_of), as_of)
    return {
        **fields(result, "month", "actual_monthly_total", "possible_duplicate_total", "counts"),
        "items": [
            fields(item, "kind", "basis", "amount", "counts_toward_total")
            for item in result.items[:12]
        ],
    }


def _forecast(db: Session, user_id: UUID, as_of: date) -> dict:
    result = forecast.forecast(db, user_id, 3, as_of)
    try:
        cashflow = forecast.cashflow(db, user_id, 30, as_of)
    except AppError as exc:
        if exc.code != "BALANCE_REQUIRED":
            raise
        cash = {"unavailable_reason": exc.code}
    else:
        cash = fields(
            cashflow,
            "days",
            "starting_balance",
            "ending_balance",
            "minimum_balance",
            "first_low_balance_date",
        )
    return {
        "history_months": result.history_months,
        "confidence": result.confidence.level,
        "estimated_starting_balance": fields(result.balance, "starting_balance")[
            "starting_balance"
        ],
        "stale_snapshot_count": result.balance.stale_count,
        "months": [
            fields(item, "month", "income", "expenses", "investments", "projected_closing_balance")
            for item in result.forecasts
        ],
        "projected_cashflow": cash,
    }


def _health(db: Session, user_id: UUID, as_of: date) -> dict:
    result = health.health_score(db, user_id, as_of)
    return {
        **fields(
            result, "score", "band", "factors_available", "missing_factors", "recommendations"
        ),
        "factors": [
            fields(item, "id", "score", "value", "value_unit", "missing_reason")
            for item in result.factors
        ],
    }


def collect(db: Session, user_id: UUID, body: ChatRequest) -> dict:
    as_of = today_ist()
    real = db.scalar(select(has_real_finance(user_id)))
    summaries = {
        "accounts": _accounts,
        "budgets": _budgets,
        "recurring": _recurring,
        "leaks": _leaks,
        "forecast": _forecast,
        "health": _health,
    }
    facts = {"as_of": str(as_of), "currency": "INR", "dataset": "real" if real else "demo_or_empty"}
    for area in body.areas:
        if area in summaries:
            facts[area] = summaries[area](db, user_id, as_of)
        elif area == "spending":
            facts[area] = _spending(db, user_id, body, as_of)
        elif area == "stress_test" and body.stress_test is not None:
            result = simulations.stress(db, user_id, body.stress_test)
            keys = (
                "starting_balance",
                "ending_balance",
                "minimum_balance",
                "first_low_balance_date",
            )
            facts[area] = {
                "dataset": "real",
                "kind": result.scenario.kind,
                "days": result.baseline.days,
                "baseline": fields(result.baseline, *keys),
                "projected": fields(result.projected, *keys),
                **fields(result, "delta", "disclaimer"),
            }
        elif area == "digital_twin" and body.digital_twin is not None:
            result = simulations.what_if(db, user_id, body.digital_twin)
            facts[area] = {
                "dataset": "real",
                "confidence": result.basis.confidence.level,
                "actual_month_to_date": result.basis.actual_month_to_date.model_dump(mode="json"),
                **fields(result, "months", "disclaimer"),
            }
    return facts
