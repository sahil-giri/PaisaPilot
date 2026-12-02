"""Forecasting (M4). One shared loader (`load_finance`) reads everything the forecast and the
health score need for one user in a few user-scoped queries; the engines do the maths."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.money import format_inr, format_money, quantize_money
from app.core.time import add_months, month_end, month_start, today_ist
from app.db.financial_scope import financial_select
from app.engines import forecast as engine
from app.engines.analytics import TxnRecord
from app.engines.recurring import TrackedPayment
from app.models.account import Account
from app.models.profile import FinancialProfile
from app.schemas.common import Alert
from app.schemas.forecast import (
    AccountBalanceOut,
    AccuracyOut,
    BacktestMonthOut,
    BalanceOut,
    CashflowResponse,
    CheckOut,
    ConfidenceOut,
    DayOut,
    FlowsOut,
    ForecastResponse,
    MonthForecastOut,
)
from app.services import recurring as recurring_svc
from app.services.analytics import fetch_ledger

LEDGER_MONTHS = 6  # 3 history months + 3 more for the backtest (and the health score)


@dataclass
class FinanceData:
    as_of: date
    records: list[TxnRecord]  # from 6 full months before as_of's month up to as_of
    tracked: list[TrackedPayment]
    accounts: list[engine.AccountSnapshot]
    profile: FinancialProfile | None


def load_finance(
    db: Session, user_id: UUID, as_of: date, months: int = LEDGER_MONTHS
) -> FinanceData:
    since = add_months(month_start(as_of), -months)
    return FinanceData(
        as_of=as_of,
        records=fetch_ledger(db, user_id, since, as_of),
        tracked=[recurring_svc.to_tracked(p) for p in recurring_svc._tracked_rows(db, user_id)],
        accounts=[
            engine.AccountSnapshot(
                a.id, a.name, a.account_type, a.current_balance, a.balance_as_of, a.is_active
            )
            for a in db.scalars(financial_select(Account, user_id))
        ],
        profile=db.scalar(financial_select(FinancialProfile, user_id)),
    )


def _label(m: date) -> str:
    return m.strftime("%Y-%m")


def _flows(f: engine.Flows) -> FlowsOut:
    return FlowsOut(income=f.income, expenses=f.expenses, investments=f.investments)


def _balance_out(b: engine.LiquidBalance) -> BalanceOut:
    return BalanceOut(
        starting_balance=b.total,
        accounts=[
            AccountBalanceOut(
                account_id=a.account_id,
                name=a.name,
                entered_balance=a.entered_balance,
                balance_as_of=a.balance_as_of,
                balance_today=a.balance_today,
                is_stale=a.is_stale,
            )
            for a in b.accounts
        ],
        accounts_without_balance=b.accounts_without_balance,
        unassigned_transaction_count=b.unassigned_transaction_count,
        stale_count=b.stale_count,
    )


def _threshold(data: FinanceData, history: list[date]) -> tuple[Decimal, str]:
    if data.profile is not None and data.profile.low_balance_threshold is not None:
        return data.profile.low_balance_threshold, "profile"
    totals = [
        engine.month_totals(data.records, m, data.tracked, variable_only=False).expenses
        for m in history
    ]
    average = sum(totals, Decimal(0)) / len(totals) if totals else Decimal(0)
    return engine.default_threshold(average), "default"


def _low_balance_alerts(projection: engine.Projection, threshold: Decimal) -> list[Alert]:
    alerts = []
    minimum = projection.minimum
    if minimum is None:
        return alerts
    if minimum.balance < 0:
        alerts.append(
            Alert(
                severity="critical",
                code="NEGATIVE_BALANCE_PROJECTED",
                message=(
                    f"Your cash may run out: projected {format_inr(minimum.balance)} on "
                    f"{minimum.day.day} {minimum.day.strftime('%b %Y')}."
                ),
                details={
                    "date": minimum.day.isoformat(),
                    "projectedBalance": format_money(minimum.balance),
                },
            )
        )
    first = projection.first_below(threshold)
    if first is not None:
        alerts.append(
            Alert(
                severity="warning",
                code="LOW_BALANCE_PROJECTED",
                message=(
                    f"Your cash may fall below your {format_inr(threshold)} low-balance level on "
                    f"{first.day.day} {first.day.strftime('%b %Y')} (projected "
                    f"{format_inr(first.balance)})."
                ),
                details={
                    "date": first.day.isoformat(),
                    "projectedBalance": format_money(first.balance),
                    "threshold": format_money(threshold),
                },
            )
        )
    return alerts


def forecast(
    db: Session, user_id: UUID, months: int, as_of: date | None = None
) -> ForecastResponse:
    data = load_finance(db, user_id, as_of or today_ist())
    history, forecasts = engine.forecast_months(data.records, data.tracked, data.as_of, months)
    balance = engine.liquid_balance(data.accounts, data.records, data.as_of)
    closing: dict[date, Decimal] = {}
    alerts: list[Alert] = []
    if balance.total is not None:
        last = month_end(forecasts[-1].month)
        projection = engine.project(
            balance.total, data.tracked, forecasts[0].variable, data.as_of + timedelta(days=1), last
        )
        by_day = {d.day: d.balance for d in projection.days}
        closing = {f.month: by_day[month_end(f.month)] for f in forecasts}
        alerts = _low_balance_alerts(projection, _threshold(data, history)[0])
    conf = engine.confidence(data.records, data.tracked, data.as_of, history)
    accuracy = engine.backtest(data.records, data.tracked, data.as_of)
    return ForecastResponse(
        as_of=data.as_of,
        algorithm_version=engine.ALGORITHM_VERSION,
        horizon_months=months,
        history_months=[_label(m) for m in history],
        forecasts=[
            MonthForecastOut(
                month=_label(f.month),
                income=f.total.income,
                expenses=f.total.expenses,
                investments=f.total.investments,
                net_surplus=f.net_surplus,
                cash_after_investments=f.cash_after_investments,
                recurring=_flows(f.recurring),
                variable=_flows(f.variable),
                projected_closing_balance=closing.get(f.month),
            )
            for f in forecasts
        ],
        confidence=confidence_response(conf),
        accuracy=None
        if accuracy is None
        else AccuracyOut(
            months_evaluated=len(accuracy.months),
            expenses_wape=accuracy.expenses_wape,
            reason=accuracy.reason,
            per_month=[
                BacktestMonthOut(
                    month=_label(m.month),
                    actual=m.actual,
                    forecast=m.forecast,
                    absolute_error=m.absolute_error,
                    percentage_error=m.percentage_error,
                )
                for m in accuracy.months
            ],
        ),
        accuracy_unavailable_reason="insufficient_history" if accuracy is None else None,
        balance=_balance_out(balance),
        alerts=alerts,
    )


def confidence_response(conf: engine.Confidence) -> ConfidenceOut:
    return ConfidenceOut(
        level=conf.level,
        checks=[CheckOut(code=c.code, met=c.met, message=c.message) for c in conf.checks],
    )


def require_opening_balance(balance: engine.LiquidBalance) -> Decimal:
    if balance.total is None:
        raise AppError(
            422,
            "BALANCE_REQUIRED",
            "Add a current balance to at least one savings, current, wallet or cash account "
            "to project your cash flow",
            {"accountsWithoutBalance": balance.accounts_without_balance},
        )
    return balance.total


def cashflow(db: Session, user_id: UUID, days: int, as_of: date | None = None) -> CashflowResponse:
    data = load_finance(db, user_id, as_of or today_ist())
    balance = engine.liquid_balance(data.accounts, data.records, data.as_of)
    opening = require_opening_balance(balance)
    history = engine.active_months(data.records, engine.history_months(data.as_of))
    baseline = engine.variable_baseline(data.records, history, data.tracked)
    projection = engine.project(
        opening,
        data.tracked,
        baseline,
        data.as_of + timedelta(days=1),
        data.as_of + timedelta(days=days),
    )
    threshold, source = _threshold(data, history)
    return cashflow_response(data.as_of, balance, projection, threshold, source)


def cashflow_response(
    as_of: date,
    balance: engine.LiquidBalance,
    projection: engine.Projection,
    threshold: Decimal,
    source: str,
) -> CashflowResponse:
    minimum = projection.minimum
    first_low = projection.first_below(threshold)
    return CashflowResponse(
        as_of=as_of,
        algorithm_version=engine.ALGORITHM_VERSION,
        days=len(projection.days),
        starting_balance=balance.total,
        ending_balance=projection.days[-1].balance,
        low_balance_threshold=quantize_money(threshold),
        threshold_source=source,
        minimum_balance=minimum.balance,
        minimum_balance_date=minimum.day,
        first_low_balance_date=first_low.day if first_low else None,
        balance=_balance_out(balance),
        daily=[
            DayOut(date=d.day, inflow=d.inflow, outflow=d.outflow, balance=d.balance)
            for d in projection.days
        ],
        alerts=_low_balance_alerts(projection, threshold),
    )
