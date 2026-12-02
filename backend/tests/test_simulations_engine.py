from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.engines import forecast, simulations
from app.models.enums import Frequency
from tests.test_forecast_health_api_unit import RENT, SALARY

D = Decimal
FIRST = date(2027, 1, 1)
LAST = date(2027, 1, 10)


def test_stresses_use_immutable_daily_flows_and_independent_projections():
    variable = forecast.Flows(income=D("310.00"), expenses=D("62.00"))
    scheduled = (SALARY, RENT)
    flows = tuple(forecast.daily_flows(scheduled, variable, FIRST, LAST))
    opening = D("30000.00")
    before = forecast.project_flows(opening, flows)
    cut = simulations.reduce_income(flows, FIRST, 25)
    lost = simulations.reduce_income(flows, date(2027, 1, 2), 100)
    extra = simulations.add_flows(flows, {FIRST: forecast.Flows(expenses=D("25.00"))})

    assert cut[0].flows.income == D("75007.50")
    assert lost[0] == flows[0] and lost[1].flows.income == D("0.00")
    assert extra[0].flows.expenses == D("27.00")
    assert flows[0].flows == forecast.Flows(income=D("100010.00"), expenses=D("2.00"))
    assert forecast.project_flows(opening, flows) == before
    assert forecast.project_flows(opening, extra).days[-1].balance == (
        before.days[-1].balance - D("25.00")
    )
    assert simulations.reduce_income(flows, FIRST, 25) == cut


def test_recurring_increase_uses_only_the_targets_eligible_due_dates():
    payment = replace(
        RENT,
        frequency=Frequency.WEEKLY,
        start_date=FIRST,
        day_of_month=None,
        end_date=date(2027, 1, 8),
    )
    other = replace(RENT, start_date=date(2027, 1, 5))
    flows = tuple(forecast.daily_flows((payment, other), forecast.Flows(), FIRST, LAST))
    updated = simulations.increase_recurring_expense(flows, payment, date(2027, 1, 2), D("22.00"))
    changed = [
        (a.day, b.flows.expenses - a.flows.expenses)
        for a, b in zip(flows, updated, strict=True)
        if a != b
    ]
    assert changed == [(date(2027, 1, 8), D("22.00"))]
    assert payment.amount == RENT.amount


def test_recurring_increase_clamps_the_31st_in_short_months_without_drifting():
    start, end = date(2027, 1, 31), date(2027, 3, 31)
    payment = replace(RENT, start_date=start, day_of_month=31)
    flows = tuple(forecast.daily_flows((payment,), forecast.Flows(), start, end))
    updated = simulations.increase_recurring_expense(flows, payment, start, D("25.00"))
    expected = [date(2027, 1, 31), date(2027, 2, 28), date(2027, 3, 31)]
    assert [day.day for day in flows if day.flows.expenses] == expected
    assert [
        (a.day, b.flows.expenses - a.flows.expenses)
        for a, b in zip(flows, updated, strict=True)
        if a != b
    ] == [(day, D("25.00")) for day in expected]
