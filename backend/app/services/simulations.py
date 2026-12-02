"""Read real financial data once, then run independent what-if projections."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.time import add_months, month_end, month_start, today_ist
from app.db.financial_scope import has_real_finance
from app.engines import forecast as fc
from app.engines import simulations as sim
from app.engines.analytics import compute_totals
from app.models.enums import TxnType
from app.schemas.forecast import CashflowResponse
from app.schemas.simulations import (
    ActualMonthToDate,
    BalanceDelta,
    CompareRequest,
    CompareResponse,
    EmergencyExpense,
    FinancialPosition,
    IncomeLoss,
    IncomeReduction,
    Scenario,
    StressRequest,
    StressResponse,
    StressResult,
    TwinBasis,
    TwinMonth,
    WhatIfRequest,
    WhatIfResponse,
)
from app.services import forecast

VERSION = "simulations-1.0"
DISCLAIMER = (
    "Starting cash is estimated from user-entered snapshots and recorded account activity. "
    "Baseline and scenario cash are projections, not bank balances or financial advice. "
    "The model does not account for tax changes, borrowing, investment returns, or changes "
    "in spending behavior."
)


def _load_real(db: Session, user_id: UUID, as_of: date) -> forecast.FinanceData:
    # Both the decision and loader run on the same repeatable-read snapshot.
    if not db.scalar(select(has_real_finance(user_id))):
        return forecast.FinanceData(as_of, [], [], [], None)
    return forecast.load_finance(db, user_id, as_of)


def _ledger_start(as_of: date) -> date:
    return add_months(month_start(as_of), -forecast.LEDGER_MONTHS)


def _has_old_snapshot(balance: fc.LiquidBalance, as_of: date) -> bool:
    return any(account.balance_as_of < _ledger_start(as_of) for account in balance.accounts)


def _disclaimer(balance: fc.LiquidBalance, as_of: date) -> str:
    if _has_old_snapshot(balance, as_of):
        return DISCLAIMER + " Some snapshots predate the loaded ledger and may miss activity."
    return DISCLAIMER


@dataclass(frozen=True)
class StressBaseline:
    flows: tuple[fc.DailyFlows, ...]
    response: CashflowResponse
    balance: fc.LiquidBalance
    opening_cash: Decimal
    threshold: Decimal
    threshold_source: str


def _stress_baseline(data: forecast.FinanceData, days: int) -> StressBaseline:
    balance = fc.liquid_balance(data.accounts, data.records, data.as_of)
    opening_cash = forecast.require_opening_balance(balance)
    history = fc.active_months(data.records, fc.history_months(data.as_of))
    variable = fc.variable_baseline(data.records, history, data.tracked)
    first, last = data.as_of + timedelta(days=1), data.as_of + timedelta(days=days)
    flows = tuple(fc.daily_flows(data.tracked, variable, first, last))
    threshold, source = forecast._threshold(data, history)
    response = forecast.cashflow_response(
        data.as_of, balance, fc.project_flows(opening_cash, flows), threshold, source
    )
    return StressBaseline(flows, response, balance, opening_cash, threshold, source)


def _validate_date(value: date, first: date, last: date) -> None:
    if not first <= value <= last:
        raise AppError(
            422, "VALIDATION_ERROR", "The scenario date must be in the projection window"
        )


def _stress_flows(
    data: forecast.FinanceData, baseline: tuple[fc.DailyFlows, ...], scenario: Scenario
) -> tuple[fc.DailyFlows, ...]:
    day = scenario.date if isinstance(scenario, EmergencyExpense) else scenario.start_date
    _validate_date(day, baseline[0].day, baseline[-1].day)
    match scenario:
        case EmergencyExpense():
            return sim.add_flows(baseline, {day: fc.Flows(expenses=scenario.amount)})
        case IncomeReduction():
            return sim.reduce_income(baseline, day, scenario.percent)
        case IncomeLoss():
            return sim.reduce_income(baseline, day, 100)
        case _:
            payment = next(
                (
                    payment
                    for payment in data.tracked
                    if payment.id == scenario.recurring_payment_id
                    and payment.is_active
                    and payment.txn_type == TxnType.EXPENSE
                    and (payment.end_date is None or payment.end_date >= day)
                ),
                None,
            )
            if payment is None:
                raise AppError(404, "RECURRING_NOT_FOUND", "Recurring expense not found")
            return sim.increase_recurring_expense(baseline, payment, day, scenario.increase_amount)


def _stress_result(
    data: forecast.FinanceData, baseline: StressBaseline, scenario: Scenario
) -> StressResult:
    flows = _stress_flows(data, baseline.flows, scenario)
    projection = fc.project_flows(baseline.opening_cash, flows)
    projected = forecast.cashflow_response(
        data.as_of, baseline.balance, projection, baseline.threshold, baseline.threshold_source
    )
    return StressResult(
        scenario=scenario,
        projected=projected,
        delta=BalanceDelta(
            ending_balance=projected.ending_balance - baseline.response.ending_balance,
            minimum_balance=projected.minimum_balance - baseline.response.minimum_balance,
        ),
    )


def stress(db: Session, user_id: UUID, body: StressRequest) -> StressResponse:
    data = _load_real(db, user_id, today_ist())
    baseline = _stress_baseline(data, body.days)
    result = _stress_result(data, baseline, body.scenario)
    return StressResponse(
        as_of=data.as_of,
        algorithm_version=VERSION,
        baseline=baseline.response,
        scenario=result.scenario,
        projected=result.projected,
        delta=result.delta,
        disclaimer=_disclaimer(baseline.balance, data.as_of),
    )


def compare(db: Session, user_id: UUID, body: CompareRequest) -> CompareResponse:
    data = _load_real(db, user_id, today_ist())
    baseline = _stress_baseline(data, body.days)
    return CompareResponse(
        as_of=data.as_of,
        algorithm_version=VERSION,
        baseline=baseline.response,
        results=[_stress_result(data, baseline, scenario) for scenario in body.scenarios],
        disclaimer=_disclaimer(baseline.balance, data.as_of),
    )


def _position(flows: fc.Flows, closing: Decimal | None) -> FinancialPosition:
    return FinancialPosition(
        income=flows.income,
        expenses=flows.expenses,
        investments=flows.investments,
        net_surplus=flows.income - flows.expenses,
        cash_after_investments=flows.net,
        projected_closing_balance=closing,
    )


def _closing_balances(
    data: forecast.FinanceData,
    balance: fc.LiquidBalance,
    forecasts: list[fc.MonthForecast],
    changes: dict[date, fc.Flows],
) -> tuple[dict[date, Decimal], dict[date, Decimal]]:
    if balance.total is None:
        return {}, {}
    flows = tuple(
        fc.daily_flows(
            data.tracked,
            forecasts[0].variable,
            data.as_of + timedelta(days=1),
            month_end(forecasts[-1].month),
        )
    )
    ends = {month_end(item.month): item.month for item in forecasts}

    def closing(series: tuple[fc.DailyFlows, ...], opening: Decimal) -> dict[date, Decimal]:
        return {
            ends[day.day]: day.balance
            for day in fc.project_flows(opening, series).days
            if day.day in ends
        }

    return closing(flows, balance.total), closing(sim.add_flows(flows, changes), balance.total)


def what_if(db: Session, user_id: UUID, body: WhatIfRequest) -> WhatIfResponse:
    data = _load_real(db, user_id, today_ist())
    history, forecasts = fc.forecast_months(data.records, data.tracked, data.as_of, body.months)
    first, last = forecasts[0].month, month_end(forecasts[-1].month)
    changes: dict[date, fc.Flows] = {}
    monthly: dict[date, fc.Flows] = {}
    for change in body.adjustments:
        _validate_date(change.date, first, last)
        extra = (
            fc.Flows(income=change.amount)
            if change.kind == "extra_income"
            else fc.Flows(expenses=change.amount)
        )
        changes[change.date] = changes.get(change.date, fc.Flows()) + extra
        month = month_start(change.date)
        monthly[month] = monthly.get(month, fc.Flows()) + extra

    balance = fc.liquid_balance(data.accounts, data.records, data.as_of)
    before, after = _closing_balances(data, balance, forecasts, changes)
    months = []
    for item in forecasts:
        current, projected = before.get(item.month), after.get(item.month)
        delta = monthly.get(item.month, fc.Flows())
        months.append(
            TwinMonth(
                month=item.month.strftime("%Y-%m"),
                baseline=_position(item.total, current),
                projected=_position(item.total + delta, projected),
                delta=_position(
                    delta,
                    projected - current if projected is not None and current is not None else None,
                ),
            )
        )
    actual = compute_totals(
        record
        for record in data.records
        if month_start(data.as_of) <= record.txn_date <= data.as_of
    )
    return WhatIfResponse(
        as_of=data.as_of,
        algorithm_version=VERSION,
        horizon_months=body.months,
        adjustments=body.adjustments,
        basis=TwinBasis(
            history_months=[month.strftime("%Y-%m") for month in history],
            confidence=forecast.confidence_response(
                fc.confidence(data.records, data.tracked, data.as_of, history)
            ),
            balance=forecast._balance_out(balance),
            actual_month_to_date=ActualMonthToDate(
                month=data.as_of.strftime("%Y-%m"),
                income=actual.income,
                expenses=actual.expenses,
                investments=actual.investments,
            ),
            balance_ledger_start=_ledger_start(data.as_of),
            has_snapshots_before_ledger=_has_old_snapshot(balance, data.as_of),
        ),
        months=months,
        disclaimer=_disclaimer(balance, data.as_of),
    )
