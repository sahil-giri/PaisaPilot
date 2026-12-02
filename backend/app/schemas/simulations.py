"""Request and response contracts for stateless financial simulations."""

import re
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BeforeValidator, Field

from app.schemas.common import ApiModel, ApiRequest, Money, PositiveMoney
from app.schemas.forecast import BalanceOut, CashflowResponse, ConfidenceOut, FlowsOut


def _iso_date(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Use a date in YYYY-MM-DD format")
    return value


def _plain_amount(value: object) -> str:
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", value):
        raise ValueError("Use a plain INR amount with up to two decimal places")
    return value


ScenarioDate = Annotated[date, BeforeValidator(_iso_date)]
ScenarioAmount = Annotated[PositiveMoney, BeforeValidator(_plain_amount)]
Days = Annotated[int, Field(strict=True, ge=7, le=60)]


class EmergencyExpense(ApiRequest):
    kind: Literal["emergency_expense"]
    amount: ScenarioAmount
    date: ScenarioDate


class IncomeReduction(ApiRequest):
    kind: Literal["income_reduction"]
    percent: Annotated[int, Field(strict=True, ge=1, le=99)]
    start_date: ScenarioDate


class IncomeLoss(ApiRequest):
    kind: Literal["income_loss"]
    start_date: ScenarioDate


class RecurringExpenseIncrease(ApiRequest):
    kind: Literal["recurring_expense_increase"]
    recurring_payment_id: UUID
    increase_amount: ScenarioAmount
    start_date: ScenarioDate


Scenario = Annotated[
    EmergencyExpense | IncomeReduction | IncomeLoss | RecurringExpenseIncrease,
    Field(discriminator="kind"),
]


class StressRequest(ApiRequest):
    days: Days
    scenario: Scenario


class CompareRequest(ApiRequest):
    days: Days
    scenarios: Annotated[list[Scenario], Field(min_length=2, max_length=5)]


class BalanceDelta(ApiModel):
    ending_balance: Money
    minimum_balance: Money


class StressResult(ApiModel):
    scenario: Scenario
    projected: CashflowResponse
    delta: BalanceDelta


class StressResponse(StressResult):
    as_of: date
    algorithm_version: str
    baseline: CashflowResponse
    disclaimer: str


class CompareResponse(ApiModel):
    as_of: date
    algorithm_version: str
    baseline: CashflowResponse
    results: list[StressResult]
    disclaimer: str


class Adjustment(ApiRequest):
    kind: Literal["extra_income", "extra_expense"]
    amount: ScenarioAmount
    date: ScenarioDate


class WhatIfRequest(ApiRequest):
    months: Annotated[int, Field(strict=True, ge=1, le=3)]
    adjustments: Annotated[list[Adjustment], Field(min_length=1, max_length=12)]


class ActualMonthToDate(FlowsOut):
    month: str


class TwinBasis(ApiModel):
    history_months: list[str]
    confidence: ConfidenceOut
    balance: BalanceOut
    actual_month_to_date: ActualMonthToDate
    balance_ledger_start: date
    has_snapshots_before_ledger: bool


class FinancialPosition(ApiModel):
    income: Money
    expenses: Money
    investments: Money
    net_surplus: Money
    cash_after_investments: Money
    projected_closing_balance: Money | None


class TwinMonth(ApiModel):
    month: str
    baseline: FinancialPosition
    projected: FinancialPosition
    delta: FinancialPosition


class WhatIfResponse(ApiModel):
    as_of: date
    algorithm_version: str
    horizon_months: int
    adjustments: list[Adjustment]
    basis: TwinBasis
    months: list[TwinMonth]
    disclaimer: str
