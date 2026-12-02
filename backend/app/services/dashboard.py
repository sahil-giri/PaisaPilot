"""Dashboard overview use-case: one user-scoped fetch, then pure calculations.

Data access reuses app.services.analytics (fetch_records is always filtered by user_id) and the
maths reuses app.engines.analytics through app.engines.dashboard.
"""

from datetime import date
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.time import today_ist
from app.engines import dashboard as engine
from app.schemas.dashboard import (
    DashboardAvailability,
    DashboardCashflowPoint,
    DashboardCategorySpend,
    DashboardMonthSummary,
    DashboardOverview,
)
from app.services.analytics import category_lookup, fetch_records

# v1 availability (contract v0.3, D14): health score and leaks arrive in Phase 2; upcoming
# bills only once real users can manage recurring payments through the API.
AVAILABILITY_V1 = DashboardAvailability(health_score=False, upcoming_bills=False, leaks=False)


def overview_response(result: engine.DashboardResult) -> DashboardOverview:
    """Map computed figures to the API response. Pure: no database access."""
    t = result.this_month
    return DashboardOverview(
        as_of=result.as_of,
        availability=AVAILABILITY_V1,
        health_score=None,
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
        upcoming_bills=[],
        upcoming_bills_total=None,
        leaks=[],
        leaks_monthly_total=None,
        algorithm_version=engine.DASHBOARD_VERSION,
    )


def get_overview(db: Session, user_id: UUID, as_of: date | None = None) -> DashboardOverview:
    """`as_of` defaults to today in IST; tests pin it. Not exposed as a query parameter."""
    as_of = as_of or today_ist()
    start, end = engine.fetch_window(as_of)
    records = fetch_records(db, user_id, start, end)
    categories = category_lookup(db, user_id)
    return overview_response(engine.build_dashboard(records, as_of, categories))
