"""M2 budget engine: usage, status boundaries, projection, totals, recommendations."""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest

from app.engines import budgets as b
from app.models.enums import TxnType
from tests.ledger import new_id, txn

FOOD, GROC, RENT = new_id(), new_id(), new_id()
DEC, NOV = date(2026, 12, 1), date(2026, 11, 1)


def line(limit="5000.00", category=FOOD):
    return b.BudgetLine(uuid.uuid4(), category, D(limit))


def usage(records, limit="5000.00", month=NOV, as_of=date(2026, 12, 2)):
    [u] = b.evaluate([line(limit)], records, month, as_of)
    return u


def food(d, amount, **kw):
    return txn(d, amount, "Swiggy", category_id=FOOD, **kw)


# ---------- spend ----------


def test_only_expenses_in_the_category_and_month_count():
    records = [
        food(date(2026, 11, 3), "1200.50"),
        food(date(2026, 11, 30), "799.50"),
        food(date(2026, 10, 31), "999.00"),  # previous month
        food(date(2026, 12, 1), "999.00"),  # next month
        txn(date(2026, 11, 5), "300.00", "Swiggy", TxnType.INCOME, category_id=FOOD),  # refund
        txn(date(2026, 11, 5), "450.00", "Big Bazaar", category_id=GROC),
        txn(date(2026, 11, 5), "9000.00", "HDFC", TxnType.TRANSFER, category_id=FOOD),
    ]
    u = usage(records)
    assert (u.spent, u.transaction_count) == (D("2000.00"), 2)


def test_remaining_over_and_utilization_precision():
    u = usage([food(date(2026, 11, 3), "1666.67")])
    assert (u.remaining, u.over_by, u.utilization) == (D("3333.33"), D("0.00"), D("0.3333"))
    over = usage([food(date(2026, 11, 3), "5420.00")])
    assert (over.remaining, over.over_by, over.utilization) == (D("0.00"), D("420.00"), D("1.0840"))


# ---------- status boundaries ----------


@pytest.mark.parametrize(
    "spent,status",
    [
        ("0.00", "healthy"),
        ("3999.99", "healthy"),  # 79.99%
        ("4000.00", "warning"),  # exactly 80%
        ("5000.00", "warning"),  # exactly the limit: not exceeded
        ("5000.01", "exceeded"),
    ],
)
def test_status_boundaries(spent, status):
    records = [food(date(2026, 11, 3), spent)] if spent != "0.00" else []
    assert usage(records).status == status


def test_projection_rules():
    # current month: none before the 5th, spent / elapsed from the 5th
    assert b.projected_spend(D("1000.00"), DEC, date(2026, 12, 4)) is None
    assert b.projected_spend(D("1000.00"), DEC, date(2026, 12, 5)) == D("6200.00")  # x 31/5
    assert b.projected_spend(D("1000.00"), NOV, date(2026, 12, 5)) == D("1000.00")  # past
    assert b.projected_spend(D("0.00"), date(2027, 1, 1), date(2026, 12, 5)) is None  # future


def test_projected_overspend_is_a_warning():
    # 10 Dec: Rs 2,000 spent of Rs 5,000 (40%) projects to Rs 6,200 -> warning
    u = usage([food(date(2026, 12, 3), "2000.00")], month=DEC, as_of=date(2026, 12, 10))
    assert u.projected_spend == D("6200.00") and u.status == "warning"
    early = usage([food(date(2026, 12, 3), "2000.00")], month=DEC, as_of=date(2026, 12, 4))
    assert early.projected_spend is None and early.status == "healthy"


def test_future_month_has_no_spend():
    u = usage([food(date(2026, 12, 1), "999.00")], month=date(2027, 1, 1))
    assert (u.spent, u.projected_spend, u.status) == (D("0.00"), None, "healthy")


def test_month_phase():
    as_of = date(2026, 12, 2)
    assert [b.month_phase(m, as_of) for m in (NOV, DEC, date(2027, 1, 1))] == [
        "past",
        "current",
        "future",
    ]


# ---------- totals ----------


def test_totals_and_worst_status():
    lines = [line("5000.00", FOOD), line("12000.00", GROC)]
    records = [
        food(date(2026, 11, 3), "5100.00"),
        txn(date(2026, 11, 4), "6000.00", "Big Bazaar", category_id=GROC),
    ]
    usages = b.evaluate(lines, records, NOV, date(2026, 12, 2))
    t = b.totals(usages)
    assert (t.limit, t.spent, t.remaining, t.over_by) == (
        D("17000.00"),
        D("11100.00"),
        D("5900.00"),
        D("0.00"),
    )
    assert t.utilization == D("0.6529") and t.status == "exceeded"
    assert t.counts == {"healthy": 1, "warning": 0, "exceeded": 1}


def test_totals_without_budgets():
    t = b.totals([])
    assert (t.limit, t.utilization, t.status) == (D("0.00"), None, None)


# ---------- recommendations ----------


def history(category, amounts_by_month):
    return [txn(m.replace(day=10), a, "X", category_id=category) for m, a in amounts_by_month]


def test_recommendation_median_factor_and_rounding():
    records = history(
        FOOD,
        [
            (date(2026, 9, 1), "4800.00"),
            (date(2026, 10, 1), "5252.42"),
            (date(2026, 11, 1), "4100.00"),
        ],
    )
    records += history(
        GROC,
        [
            (date(2026, 9, 1), "11000.00"),
            (date(2026, 10, 1), "12000.00"),
            (date(2026, 11, 1), "11500.00"),
        ],
    )
    recs = {r.category_id: r for r in b.recommend(records, DEC, {GROC: True})}
    assert recs[FOOD].median_monthly_spend == D("4800.00")
    assert recs[FOOD].recommended_limit == D("4400.00")  # 4800 x 0.90 = 4320 -> 4400
    assert recs[FOOD].basis == "discretionary_minus_10_percent"
    assert recs[GROC].recommended_limit == D("12100.00")  # 11500 x 1.05 = 12075 -> 12100
    assert recs[GROC].basis == "essential_plus_5_percent" and recs[GROC].months_of_history == 3


def test_months_without_any_activity_are_not_counted_as_zero():
    # the user started in October: September has no transactions at all
    records = history(FOOD, [(date(2026, 10, 1), "4000.00"), (date(2026, 11, 1), "5000.00")])
    [r] = b.recommend(records, DEC, {})
    assert r.months_of_history == 2 and r.median_monthly_spend == D("4500.00")


def test_a_month_with_activity_but_no_category_spend_counts_as_zero():
    records = history(FOOD, [(date(2026, 9, 1), "3000.00"), (date(2026, 11, 1), "3000.00")])
    records.append(txn(date(2026, 10, 15), "500.00", "Y", category_id=GROC))
    rec = {r.category_id: r for r in b.recommend(records, DEC, {})}[FOOD]
    assert rec.median_monthly_spend == D("3000.00")  # median of 3000, 0, 3000


def test_insufficient_history_and_extra_categories():
    records = history(FOOD, [(date(2026, 11, 1), "4000.00")])
    recs = {r.category_id: r for r in b.recommend(records, DEC, {}, extra_categories=[RENT])}
    assert recs[FOOD].basis == "insufficient_history" and recs[FOOD].recommended_limit is None
    assert recs[RENT].months_of_history == 1


def test_category_with_no_spend_gets_no_limit():
    records = history(FOOD, [(date(2026, 10, 1), "4000.00"), (date(2026, 11, 1), "5000.00")])
    rec = {r.category_id: r for r in b.recommend(records, DEC, {}, [RENT])}[RENT]
    assert rec.median_monthly_spend == D("0.00") and rec.recommended_limit is None
