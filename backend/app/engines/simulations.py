"""Pure transformations of immutable baseline flows."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import date
from decimal import Decimal

from app.core.money import quantize_money
from app.engines import schedule
from app.engines.forecast import DailyFlows, Flows
from app.engines.recurring import TrackedPayment


def add_flows(
    baseline: tuple[DailyFlows, ...], changes: Mapping[date, Flows]
) -> tuple[DailyFlows, ...]:
    return tuple(
        replace(day, flows=day.flows + changes[day.day]) if day.day in changes else day
        for day in baseline
    )


def reduce_income(
    baseline: tuple[DailyFlows, ...], start: date, percent: int
) -> tuple[DailyFlows, ...]:
    remaining = Decimal(100 - percent) / Decimal(100)
    return tuple(
        replace(day, flows=replace(day.flows, income=quantize_money(day.flows.income * remaining)))
        if day.day >= start
        else day
        for day in baseline
    )


def increase_recurring_expense(
    baseline: tuple[DailyFlows, ...], payment: TrackedPayment, start: date, increase: Decimal
) -> tuple[DailyFlows, ...]:
    occurrences = schedule.occurrences(
        payment.frequency,
        payment.start_date,
        payment.day_of_month,
        start,
        baseline[-1].day,
        payment.end_date,
    )
    return add_flows(baseline, dict.fromkeys(occurrences, Flows(expenses=increase)))
