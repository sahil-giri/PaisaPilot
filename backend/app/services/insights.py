"""Spending intelligence (M3). Loads the user's data once per request (one transaction query,
one category query, one recurring query) and runs the pure engines in engines/insights.py,
engines/recurring.py (M1) and engines/budgets.py (M2). Everything is scoped to the user."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_money, quantize_money, ratio_to_json
from app.core.time import month_start, today_ist
from app.engines import insights as engine
from app.engines import recurring as rec
from app.engines.analytics import CategoryInfo, TxnRecord
from app.models.enums import RecurringKind, TxnType
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.schemas.common import Alert
from app.schemas.insights import (
    AlertCounts,
    CategoryChangeOut,
    InsightAlerts,
    InsightSummary,
    LeakCounts,
    LeakList,
    LeakOut,
    LeakSnapshot,
    Period,
    RecurringSummary,
    SpendingInsights,
    SpendingSnapshot,
    UnusualExpenseOut,
)
from app.services import budgets as budgets_svc
from app.services import recurring as recurring_svc
from app.services.analytics import category_lookup, fetch_ledger

FEES_CATEGORY = SYSTEM_CATEGORIES_BY_SLUG["bank_charges"].id
OUTFLOWS = frozenset({TxnType.EXPENSE, TxnType.INVESTMENT})
SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2}


MONTH_PATTERN = re.compile(r"\d{4}-\d{2}")


def parse_insight_month(value: str | None, *, today: date | None = None) -> date:
    """ "YYYY-MM", not in the future; defaults to the current month (India time)."""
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
    if parsed > current:
        raise AppError(422, "INVALID_MONTH", "month cannot be in the future")
    if parsed < date(2000, 1, 1):
        raise AppError(422, "INVALID_MONTH", "month must be 2000-01 or later")
    return parsed


@dataclass
class Context:
    month: date
    as_of: date
    periods: engine.Periods
    records: list[TxnRecord]  # 365 days before the month up to the period end
    categories: dict[UUID, CategoryInfo]
    tracked: list[rec.TrackedPayment]


def _context(db: Session, user_id: UUID, month: date, as_of: date) -> Context:
    p = engine.periods(month, as_of)
    since = month - timedelta(days=rec.HISTORY_DAYS)
    return Context(
        month=month,
        as_of=as_of,
        periods=p,
        records=fetch_ledger(db, user_id, since, p.end),
        categories=category_lookup(db, user_id),
        tracked=[recurring_svc.to_tracked(r) for r in recurring_svc._tracked_rows(db, user_id)],
    )


def _label(month: date) -> str:
    return month.strftime("%Y-%m")


# ---------- spending ---------------------------------------------------------------------------


def _change_out(c: engine.CategoryChange) -> CategoryChangeOut:
    return CategoryChangeOut(
        category_id=c.category_id,
        category=c.name,
        amount=c.amount,
        share=c.share,
        transaction_count=c.transaction_count,
        previous_amount=c.previous_amount,
        change=c.change,
        change_ratio=c.change_ratio,
        is_new=c.is_new,
    )


def _unusual(ctx: Context) -> list[engine.UnusualExpense]:
    return engine.unusual_expenses(ctx.records, ctx.periods.start, ctx.periods.end, ctx.categories)


def _recurring_summary(ctx: Context) -> RecurringSummary:
    active = [t for t in ctx.tracked if t.is_active]
    outflow = [t for t in active if t.txn_type in OUTFLOWS]
    subs = [t for t in outflow if t.kind == RecurringKind.SUBSCRIPTION]

    def monthly(items):
        return quantize_money(
            sum((engine.monthly_equivalent(t.amount, t.frequency) for t in items), Decimal(0))
        )

    return RecurringSummary(
        active_count=len(active),
        monthly_outflow=monthly(outflow),
        subscription_count=len(subs),
        subscriptions_monthly=monthly(subs),
    )


def spending(
    db: Session, user_id: UUID, month: date, as_of: date | None = None
) -> SpendingInsights:
    return _spending(_context(db, user_id, month, as_of or today_ist()))


def _spending(ctx: Context) -> SpendingInsights:
    month = ctx.month
    comparison = engine.compare_spending(ctx.records, month, ctx.as_of, ctx.categories)
    p = comparison.periods
    return SpendingInsights(
        month=_label(month),
        as_of=ctx.as_of,
        algorithm_version=engine.ALGORITHM_VERSION,
        is_partial_month=p.is_partial,
        period=Period(date_from=p.start, date_to=p.end),
        compared_to=Period(date_from=p.previous_start, date_to=p.previous_end),
        total_spent=comparison.total,
        previous_total_spent=comparison.previous_total,
        change=comparison.change,
        change_ratio=comparison.change_ratio,
        categories=[_change_out(c) for c in comparison.categories],
        biggest_increases=[_change_out(c) for c in comparison.increases],
        biggest_decreases=[_change_out(c) for c in comparison.decreases],
        unusual_expenses=[
            UnusualExpenseOut(
                transaction_id=u.transaction_id,
                date=u.txn_date,
                merchant=u.merchant,
                category_id=u.category_id,
                category=u.category,
                amount=u.amount,
                typical_amount=u.typical_amount,
                times_typical=u.times_typical,
                history_count=u.history_count,
                score=u.score,
                rule=u.rule,
                explanation=u.explanation,
            )
            for u in _unusual(ctx)
        ],
        recurring=_recurring_summary(ctx),
    )


# ---------- leaks ------------------------------------------------------------------------------


def _leaks(ctx: Context) -> list[engine.Leak]:
    p = ctx.periods
    found: list[engine.Leak] = []
    # 1. price rises on tracked recurring payments (M1), paid in the period
    for t in ctx.tracked:
        if not t.is_active:
            continue
        change = rec.latest_amount_change(t, ctx.records, ctx.tracked, p.end)
        if change and p.start <= change[1].txn_date <= p.end:
            leak = engine.price_rise_leak(
                str(t.id), t.name, change[0], t.frequency, change[1].txn_date, change[1].id
            )
            if leak:
                found.append(leak)
    # 2. price rises on recurring patterns that are not tracked yet
    slugs = {cid: info.slug for cid, info in ctx.categories.items()}
    for c in rec.detect_candidates(ctx.records, p.end, ctx.tracked, slugs):
        if c.amount_change and p.start <= c.last_seen <= p.end:
            last_id = c.transaction_ids[-1] if c.transaction_ids else None
            leak = engine.price_rise_leak(
                c.match_key, c.name, c.amount_change, c.frequency, c.last_seen, last_id
            )
            if leak:
                found.append(leak)
    # 3. fees and 4. possible duplicate charges
    fees = engine.fee_leak(ctx.records, p.start, p.end, FEES_CATEGORY)
    if fees:
        found.append(fees)
    found += engine.duplicate_leaks(ctx.records, p.start, p.end)
    order = {"subscription": 0, "fees": 1, "duplicate": 2}
    return sorted(found, key=lambda leak: (order[leak.kind], -leak.amount, leak.id))


def _leak_list(ctx: Context) -> LeakList:
    leaks = _leaks(ctx)
    actual = sum((x.amount for x in leaks if x.counts_toward_total), Decimal(0))
    possible = sum((x.amount for x in leaks if not x.counts_toward_total), Decimal(0))
    return LeakList(
        month=_label(ctx.month),
        as_of=ctx.as_of,
        algorithm_version=engine.ALGORITHM_VERSION,
        period=Period(date_from=ctx.periods.start, date_to=ctx.periods.end),
        items=[
            LeakOut(
                id=x.id,
                kind=x.kind,
                basis=x.basis,
                title=x.title,
                description=x.description,
                amount=x.amount,
                counts_toward_total=x.counts_toward_total,
                transaction_ids=list(x.transaction_ids),
            )
            for x in leaks
        ],
        actual_monthly_total=quantize_money(actual),
        possible_duplicate_total=quantize_money(possible),
        counts=LeakCounts(
            subscription=sum(x.kind == "subscription" for x in leaks),
            fees=sum(x.kind == "fees" for x in leaks),
            duplicate=sum(x.kind == "duplicate" for x in leaks),
        ),
    )


def leaks(db: Session, user_id: UUID, month: date, as_of: date | None = None) -> LeakList:
    return _leak_list(_context(db, user_id, month, as_of or today_ist()))


# ---------- alerts and summary ---------------------------------------------------------------

LEAK_ALERTS = {
    "subscription": ("warning", "RECURRING_PRICE_RISE"),
    "duplicate": ("warning", "POSSIBLE_DUPLICATE_CHARGE"),
    "fees": ("info", "BANK_FEES"),
}


def _leak_alert(leak: LeakOut) -> Alert:
    severity, code = LEAK_ALERTS[leak.kind]
    return Alert(
        severity=severity,
        code=code,
        message=f"{leak.title}: {leak.description}",
        details={
            "leakId": leak.id,
            "amount": format_money(leak.amount),
            "basis": leak.basis,
            "transactionIds": [str(t) for t in leak.transaction_ids],
        },
    )


def _unusual_alert(u: UnusualExpenseOut) -> Alert:
    return Alert(
        severity="info",
        code="UNUSUAL_EXPENSE",
        message=f"Unusual expense: {u.explanation}",
        details={
            "transactionId": str(u.transaction_id) if u.transaction_id else None,
            "amount": format_money(u.amount),
            "typicalAmount": format_money(u.typical_amount),
            "timesTypical": ratio_to_json(u.times_typical) if u.times_typical else None,
        },
    )


def _counts(alerts: list[Alert]) -> AlertCounts:
    return AlertCounts(**{s: sum(a.severity == s for a in alerts) for s in SEVERITY_ORDER})


def _collect(db: Session, user_id: UUID, month: date, as_of: date):
    ctx = _context(db, user_id, month, as_of)
    spend = _spending(ctx)
    leak_list = _leak_list(ctx)
    budget_list = budgets_svc.list_budgets(db, user_id, month, as_of)
    alerts = [
        *budget_list.alerts,
        *(_leak_alert(x) for x in leak_list.items),
        *(_unusual_alert(u) for u in spend.unusual_expenses),
    ]
    alerts.sort(key=lambda a: (SEVERITY_ORDER[a.severity], a.code))
    return spend, leak_list, budget_list, alerts


def alerts(db: Session, user_id: UUID, month: date, as_of: date | None = None) -> InsightAlerts:
    as_of = as_of or today_ist()
    *_, items = _collect(db, user_id, month, as_of)
    return InsightAlerts(month=_label(month), as_of=as_of, items=items, counts=_counts(items))


def summary(db: Session, user_id: UUID, month: date, as_of: date | None = None) -> InsightSummary:
    as_of = as_of or today_ist()
    spend, leak_list, budget_list, items = _collect(db, user_id, month, as_of)
    top = max(spend.categories, key=lambda c: (c.amount, c.category), default=None)
    return InsightSummary(
        month=_label(month),
        as_of=as_of,
        is_partial_month=spend.is_partial_month,
        spending=SpendingSnapshot(
            total_spent=spend.total_spent,
            previous_total_spent=spend.previous_total_spent,
            change_ratio=spend.change_ratio,
            top_category=top.category if top and top.amount > 0 else None,
        ),
        budgets=budget_list.summary,
        leaks=LeakSnapshot(
            count=len(leak_list.items),
            actual_monthly_total=leak_list.actual_monthly_total,
            possible_duplicate_total=leak_list.possible_duplicate_total,
        ),
        unusual_expense_count=len(spend.unusual_expenses),
        alert_counts=_counts(items),
    )
