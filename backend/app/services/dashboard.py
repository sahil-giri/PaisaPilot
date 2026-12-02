"""Dashboard overview use-case (contract v0.4): one user-scoped fetch for the v0.3 figures, then
the Phase 2 parts reused from their own services: the health score (M5), upcoming bills (M1)
and money leaks (M3). No calculation is duplicated here; this module only maps results.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.time import month_start, today_ist
from app.engines import dashboard as engine
from app.engines.analytics import TxnRecord
from app.models.enums import TxnType
from app.schemas.dashboard import (
    DashboardAvailability,
    DashboardAvailabilityReasons,
    DashboardCashflowPoint,
    DashboardCategorySpend,
    DashboardHealthFactor,
    DashboardHealthScore,
    DashboardMoneyLeak,
    DashboardMonthSummary,
    DashboardOverview,
    DashboardUpcomingBill,
)
from app.schemas.health import HealthScoreResponse
from app.schemas.insights import LeakList
from app.schemas.recurring import UpcomingBills
from app.services import health as health_svc
from app.services import insights as insights_svc
from app.services import recurring as recurring_svc
from app.services.analytics import category_lookup, fetch_records

BILLS_DAYS = 30
MIN_LEAK_HISTORY_MONTHS = 2
OUTFLOWS = frozenset({TxnType.EXPENSE, TxnType.INVESTMENT})


@dataclass(frozen=True)
class Phase2Parts:
    """Results of the M1, M3 and M5 services; None where the feature is unavailable."""

    health: HealthScoreResponse | None
    bills: UpcomingBills | None  # None: no active tracked recurring payment
    leaks: LeakList | None  # None: fewer than 2 full months of history

    @property
    def health_available(self) -> bool:
        return self.health is not None and self.health.score is not None


UNAVAILABLE = Phase2Parts(health=None, bills=None, leaks=None)


def full_months_with_activity(records: list[TxnRecord], as_of: date) -> int:
    """Full calendar months before as_of's month in which anything was recorded."""
    current = month_start(as_of)
    return len({month_start(r.txn_date) for r in records if r.txn_date < current})


def phase2_parts(db: Session, user_id: UUID, as_of: date, records: list[TxnRecord]) -> Phase2Parts:
    has_tracked = any(p.is_active for p in recurring_svc._tracked_rows(db, user_id))
    enough_history = full_months_with_activity(records, as_of) >= MIN_LEAK_HISTORY_MONTHS
    return Phase2Parts(
        health=health_svc.health_score(db, user_id, as_of),
        bills=recurring_svc.upcoming(db, user_id, BILLS_DAYS, as_of) if has_tracked else None,
        leaks=insights_svc.leaks(db, user_id, month_start(as_of), as_of)
        if enough_history
        else None,
    )


def _health(parts: Phase2Parts) -> DashboardHealthScore | None:
    h = parts.health
    if not parts.health_available:
        return None
    return DashboardHealthScore(
        score=h.score,
        band=h.band,
        change_from_last_month=h.change_from_last_month,
        factors=[
            DashboardHealthFactor(id=f.id, label=f.label, score=f.score, note=f.note)
            for f in h.factors
            if f.available
        ],
    )


def _bills(parts: Phase2Parts) -> list[DashboardUpcomingBill]:
    if parts.bills is None:
        return []
    return [
        DashboardUpcomingBill(
            id=b.id,
            recurring_payment_id=b.recurring_payment_id,
            name=b.name,
            kind=b.kind.value,
            due_date=b.due_date,
            amount=b.amount,
            amount_is_estimate=b.amount_is_estimate,
            status=b.status,
        )
        for b in parts.bills.items
        if b.status != "paid" and b.txn_type in OUTFLOWS
    ]


def _leaks(parts: Phase2Parts) -> list[DashboardMoneyLeak]:
    if parts.leaks is None:
        return []
    return [
        DashboardMoneyLeak(
            id=x.id,
            title=x.title,
            description=x.description,
            kind=x.kind,
            estimated_monthly_loss=x.amount,
            basis=x.basis,
        )
        for x in parts.leaks.items
    ]


def availability(parts: Phase2Parts) -> DashboardAvailability:
    return DashboardAvailability(
        health_score=parts.health_available,
        upcoming_bills=parts.bills is not None,
        leaks=parts.leaks is not None,
        reasons=DashboardAvailabilityReasons(
            health_score=None if parts.health_available else "insufficient_data",
            upcoming_bills=None if parts.bills is not None else "no_tracked_recurring_payments",
            leaks=None if parts.leaks is not None else "insufficient_history",
        ),
    )


def overview_response(
    result: engine.DashboardResult, parts: Phase2Parts = UNAVAILABLE
) -> DashboardOverview:
    """Map computed figures to the API response. Pure: no database access."""
    t = result.this_month
    bills = _bills(parts)
    return DashboardOverview(
        as_of=result.as_of,
        availability=availability(parts),
        health_score=_health(parts),
        this_month=DashboardMonthSummary(
            month=result.month.strftime("%Y-%m"),
            income=t.income,
            expenses=t.expenses,
            investments=t.investments,
            savings_rate=t.savings_rate,
        ),
        net_surplus_this_month=t.net_savings,
        cashflow=[
            DashboardCashflowPoint(
                month=m.month.strftime("%Y-%m"),
                income=m.totals.income,
                expenses=m.totals.expenses,
            )
            for m in result.cashflow
        ],
        spending_by_category=[
            DashboardCategorySpend(
                category_id=c.category_id,
                category=c.name,
                amount=c.amount,
                share=c.share,
                change_vs_last_month=c.change_vs_last_month,
            )
            for c in result.categories
        ],
        upcoming_bills=bills,
        upcoming_bills_total=(
            sum((b.amount for b in bills), Decimal("0.00")) if parts.bills is not None else None
        ),
        leaks=_leaks(parts),
        leaks_monthly_total=parts.leaks.actual_monthly_total if parts.leaks is not None else None,
        algorithm_version=engine.DASHBOARD_VERSION,
    )


def get_overview(db: Session, user_id: UUID, as_of: date | None = None) -> DashboardOverview:
    """`as_of` defaults to today in IST; tests pin it. Not exposed as a query parameter."""
    as_of = as_of or today_ist()
    start, end = engine.fetch_window(as_of)
    records = fetch_records(db, user_id, start, end)
    categories = category_lookup(db, user_id)
    parts = phase2_parts(db, user_id, as_of, records)
    return overview_response(engine.build_dashboard(records, as_of, categories), parts)
