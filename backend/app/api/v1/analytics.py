from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.engines import analytics as engine
from app.models.enums import TxnType
from app.schemas.analytics import (
    CategoriesOut,
    CategorySpendOut,
    MerchantSpendOut,
    MonthTrendOut,
    Period,
    SummaryOut,
    TrendsOut,
)
from app.schemas.common import error_responses
from app.services import analytics as svc

router = APIRouter(prefix="/analytics", tags=["analytics"])

DateFrom = Annotated[
    date | None, Query(alias="dateFrom", description="Inclusive. Default: 1st of current month")
]
DateTo = Annotated[
    date | None, Query(alias="dateTo", description="Inclusive. Default: today (IST)")
]


@router.get("/summary", response_model=SummaryOut, responses=error_responses(401, 422))
def summary(
    user: CurrentUser,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    merchant_limit: Annotated[int, Query(alias="merchantLimit", ge=1, le=20)] = 5,
):
    start, end = svc.resolve_period(date_from, date_to)
    records = svc.fetch_records(db, user.id, start, end)
    return build_summary(records, start, end, merchant_limit)


def build_summary(
    records: list[engine.TxnRecord], start: date, end: date, merchant_limit: int
) -> SummaryOut:
    totals = engine.compute_totals(records)
    return SummaryOut(
        period=Period(date_from=start, date_to=end),
        total_income=totals.income,
        total_expenses=totals.expenses,
        total_investments=totals.investments,
        total_transfers=totals.transfers,
        net_savings=totals.net_savings,
        net_cash_flow=totals.net_cash_flow,
        savings_rate=totals.savings_rate,
        transaction_count=len(records),
        top_merchants=[
            MerchantSpendOut(
                merchant=m.merchant,
                total_spent=m.total_spent,
                transaction_count=m.transaction_count,
            )
            for m in engine.top_merchants(records, merchant_limit)
        ],
        algorithm_version=engine.ANALYTICS_VERSION,
    )


@router.get("/categories", response_model=CategoriesOut, responses=error_responses(401, 422))
def categories(
    user: CurrentUser,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    txn_type: Annotated[TxnType, Query(alias="txnType")] = TxnType.EXPENSE,
):
    start, end = svc.resolve_period(date_from, date_to)
    records = svc.fetch_records(db, user.id, start, end)
    return build_categories(records, svc.category_lookup(db, user.id), start, end, txn_type)


def build_categories(
    records: list[engine.TxnRecord],
    lookup: dict,
    start: date,
    end: date,
    txn_type: TxnType,
) -> CategoriesOut:
    rows = engine.category_breakdown(records, txn_type, lookup)
    return CategoriesOut(
        period=Period(date_from=start, date_to=end),
        txn_type=txn_type,
        total=sum((r.total for r in rows), engine.ZERO),
        items=[
            CategorySpendOut(
                category_id=r.category_id,
                slug=r.slug,
                name=r.name,
                group=r.group,
                total=r.total,
                transaction_count=r.transaction_count,
                share=r.share,
            )
            for r in rows
        ],
        algorithm_version=engine.ANALYTICS_VERSION,
    )


@router.get("/trends", response_model=TrendsOut, responses=error_responses(401, 422))
def trends(
    user: CurrentUser,
    db: DbSession,
    months: Annotated[int, Query(ge=1, le=24)] = 6,
    end_month: Annotated[
        str | None,
        Query(
            alias="endMonth",
            pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
            description="YYYY-MM. Default: current month",
        ),
    ] = None,
):
    end = svc.parse_month(end_month)
    start, last = svc.trend_range(end, months)
    records = svc.fetch_records(db, user.id, start, last)
    return build_trends(records, end, months)


def build_trends(records: list[engine.TxnRecord], end_month: date, months: int) -> TrendsOut:
    return TrendsOut(
        months=[
            MonthTrendOut(
                month=t.month.strftime("%Y-%m"),
                income=t.totals.income,
                expenses=t.totals.expenses,
                investments=t.totals.investments,
                net_savings=t.totals.net_savings,
                net_cash_flow=t.totals.net_cash_flow,
                savings_rate=t.totals.savings_rate,
            )
            for t in engine.monthly_trends(records, end_month, months)
        ],
        algorithm_version=engine.ANALYTICS_VERSION,
    )
