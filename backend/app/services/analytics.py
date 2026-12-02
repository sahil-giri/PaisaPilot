"""Analytics use-cases: fetch the user's rows (scoped), then delegate all maths to
app.engines.analytics. Aggregation happens in Python with Decimal so the exact same logic is
unit-testable without a database."""

from datetime import date
from uuid import UUID

from sqlalchemy import Select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.time import month_end, month_start, today_ist
from app.db.financial_scope import financial_select
from app.db.scoping import visible_categories_select
from app.engines import analytics as engine
from app.models.transaction import Transaction

MAX_RANGE_DAYS = 731  # two years


def resolve_period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    """Defaults: current month (IST) up to today; date_from alone runs to today; date_to
    alone starts at the first of its month."""
    today = today_ist()
    end = date_to or today
    start = date_from or month_start(end)
    if start > end:
        raise AppError(422, "INVALID_DATE_RANGE", "dateFrom must be on or before dateTo")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise AppError(
            422, "DATE_RANGE_TOO_LARGE", f"Date range cannot exceed {MAX_RANGE_DAYS} days"
        )
    return start, end


def parse_month(value: str | None) -> date:
    if value is None:
        return month_start(today_ist())
    try:
        year, month = (int(p) for p in value.split("-"))
        parsed = date(year, month, 1)
    except ValueError:
        raise AppError(422, "INVALID_MONTH", "endMonth must be YYYY-MM") from None
    if parsed > month_start(today_ist()):
        raise AppError(422, "INVALID_MONTH", "endMonth cannot be in the future")
    return parsed


def records_query(user_id: UUID, start: date, end: date) -> Select:
    return financial_select(
        Transaction,
        user_id,
        Transaction.txn_date,
        Transaction.txn_type,
        Transaction.amount,
        Transaction.category_id,
        Transaction.merchant,
    ).where(Transaction.txn_date >= start, Transaction.txn_date <= end)


def fetch_records(db: Session, user_id: UUID, start: date, end: date) -> list[engine.TxnRecord]:
    return [
        engine.TxnRecord(
            txn_date=row.txn_date,
            txn_type=row.txn_type,
            amount=row.amount,
            category_id=row.category_id,
            merchant=row.merchant,
        )
        for row in db.execute(records_query(user_id, start, end))
    ]


def category_lookup(db: Session, user_id: UUID) -> dict[UUID, engine.CategoryInfo]:
    return {
        c.id: engine.CategoryInfo(slug=c.slug, name=c.name, group=c.group)
        for c in db.scalars(visible_categories_select(user_id))
    }


def trend_range(end_month: date, months: int) -> tuple[date, date]:
    return engine.trend_months(end_month, months)[0], month_end(end_month)


def ledger_query(user_id: UUID, start: date, end: date) -> Select:
    """Like records_query, plus the details Phase 2 matching needs (ids, account, payment
    mode, reference, linked recurring payment). Ordered by date, then id."""
    return (
        financial_select(
            Transaction,
            user_id,
            Transaction.id,
            Transaction.txn_date,
            Transaction.txn_type,
            Transaction.amount,
            Transaction.category_id,
            Transaction.merchant,
            Transaction.account_id,
            Transaction.payment_mode,
            Transaction.reference,
            Transaction.recurring_payment_id,
        )
        .where(Transaction.txn_date >= start, Transaction.txn_date <= end)
        .order_by(Transaction.txn_date, Transaction.id)
    )


def fetch_ledger(db: Session, user_id: UUID, start: date, end: date) -> list[engine.TxnRecord]:
    """One user-scoped query for every Phase 2 engine that needs transaction details."""
    return [
        engine.TxnRecord(
            txn_date=row.txn_date,
            txn_type=row.txn_type,
            amount=row.amount,
            category_id=row.category_id,
            merchant=row.merchant,
            id=row.id,
            account_id=row.account_id,
            payment_mode=row.payment_mode,
            reference=row.reference,
            recurring_payment_id=row.recurring_payment_id,
        )
        for row in db.execute(ledger_query(user_id, start, end))
    ]
