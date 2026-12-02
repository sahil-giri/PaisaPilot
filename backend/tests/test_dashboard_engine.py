"""Dashboard calculations against hand-checked INR fixtures. No database.

Fixture A reproduces the API contract v0.3 example exactly (as_of 20 Nov 2026).
Fixture B = Fixture A + ₹5,000 stocks (investment) + ₹12,000 credit-card bill payment (transfer):
investments become ₹20,000 while expenses, net surplus, savings rate, cashflow and categories
stay exactly as in Fixture A.

The fixtures and EXPECTED_EXAMPLE are shared with the HTTP and integration tests.
"""

import random
from datetime import date
from decimal import Decimal

import pytest

from app.engines.analytics import CategoryInfo, TxnRecord, compute_totals
from app.engines.dashboard import (
    CASHFLOW_MONTHS,
    build_dashboard,
    change_ratio,
    comparison_window,
    fetch_window,
)
from app.models.enums import TxnType
from app.models.system_categories import SYSTEM_CATEGORIES, SYSTEM_CATEGORIES_BY_SLUG

D = Decimal
INC, EXP, INV, TRF = TxnType.INCOME, TxnType.EXPENSE, TxnType.INVESTMENT, TxnType.TRANSFER
AS_OF = date(2026, 11, 20)
LOOKUP = {c.id: CategoryInfo(c.slug, c.name, c.group) for c in SYSTEM_CATEGORIES}

# (date, type, amount, category slug or None)
FIXTURE_A_ROWS = [
    # Jun-Sep: salary + one expense matching the contract example's cashflow
    (date(2026, 6, 1), INC, "120000.00", "salary"),
    (date(2026, 6, 5), EXP, "96964.32", "other_expense"),
    (date(2026, 7, 1), INC, "120000.00", "salary"),
    (date(2026, 7, 5), EXP, "89980.95", "other_expense"),
    (date(2026, 8, 1), INC, "120000.00", "salary"),
    (date(2026, 8, 5), EXP, "90040.75", "other_expense"),
    (date(2026, 9, 1), INC, "120000.00", "salary"),
    (date(2026, 9, 5), EXP, "96052.15", "other_expense"),
    # Oct: 1-20 is the comparison window for as_of 20 Nov
    (date(2026, 10, 1), INC, "120000.00", "salary"),
    (date(2026, 10, 5), EXP, "32500.00", "loan_emi"),
    (date(2026, 10, 5), EXP, "28000.00", "rent"),
    (date(2026, 10, 8), EXP, "2410.15", "groceries"),
    (date(2026, 10, 10), INV, "15000.00", "sip_mutual_funds"),
    (date(2026, 10, 12), EXP, "1180.00", "food_delivery"),
    (date(2026, 10, 25), EXP, "5000.00", "shopping"),  # outside the 1-20 Oct window
    (date(2026, 10, 28), EXP, "32008.42", "travel"),  # brings October to 1,01,098.57
    # Nov 1-20 (month to date)
    (date(2026, 11, 1), INC, "120000.00", "salary"),
    (date(2026, 11, 5), EXP, "32500.00", "loan_emi"),
    (date(2026, 11, 5), EXP, "28000.00", "rent"),
    (date(2026, 11, 8), EXP, "2146.40", "groceries"),
    (date(2026, 11, 10), INV, "15000.00", "sip_mutual_funds"),
    (date(2026, 11, 12), EXP, "1572.00", "food_delivery"),
    (date(2026, 11, 15), EXP, "1299.00", "shopping"),
]
FIXTURE_B_EXTRA_ROWS = [
    (date(2026, 11, 12), INV, "5000.00", "stocks"),
    (date(2026, 11, 3), TRF, "12000.00", "credit_card_payment"),
]

# The contract example response (v0.4: the v0.3 figures, for a user with no Phase 2 data yet).
EXPECTED_EXAMPLE = {
    "asOf": "2026-11-20",
    "currency": "INR",
    "availability": {
        "healthScore": False,
        "upcomingBills": False,
        "leaks": False,
        "reasons": {
            "healthScore": "insufficient_data",
            "upcomingBills": "no_tracked_recurring_payments",
            "leaks": "insufficient_history",
        },
    },
    "healthScore": None,
    "thisMonth": {
        "month": "2026-11",
        "income": "120000.00",
        "expenses": "65517.40",
        "investments": "15000.00",
        "savingsRate": 0.454,
    },
    "netSurplusThisMonth": "54482.60",
    "cashflow": [
        {"month": "2026-06", "income": "120000.00", "expenses": "96964.32"},
        {"month": "2026-07", "income": "120000.00", "expenses": "89980.95"},
        {"month": "2026-08", "income": "120000.00", "expenses": "90040.75"},
        {"month": "2026-09", "income": "120000.00", "expenses": "96052.15"},
        {"month": "2026-10", "income": "120000.00", "expenses": "101098.57"},
        {"month": "2026-11", "income": "120000.00", "expenses": "65517.40"},
    ],
    "spendingByCategory": [
        {
            "categoryId": "498d397d-1efb-5ecd-bd88-4edb899dbc19",
            "category": "Loan EMI",
            "amount": "32500.00",
            "share": 0.496,
            "changeVsLastMonth": 0,
        },
        {
            "categoryId": "5b89fc46-14ab-5d1c-970c-cd038454597b",
            "category": "Rent",
            "amount": "28000.00",
            "share": 0.4274,
            "changeVsLastMonth": 0,
        },
        {
            "categoryId": "fb4946a6-9612-5b42-8af1-d5b1fa0562ae",
            "category": "Groceries",
            "amount": "2146.40",
            "share": 0.0328,
            "changeVsLastMonth": -0.1094,
        },
        {
            "categoryId": "a207ac7c-dfc4-57e8-9305-fa5b91341086",
            "category": "Food Delivery",
            "amount": "1572.00",
            "share": 0.024,
            "changeVsLastMonth": 0.3322,
        },
        {
            "categoryId": "c45dc568-65c6-57de-aa11-1a99fdcde58f",
            "category": "Shopping",
            "amount": "1299.00",
            "share": 0.0198,
            "changeVsLastMonth": None,
        },
    ],
    "upcomingBills": [],
    "upcomingBillsTotal": None,
    "leaks": [],
    "leaksMonthlyTotal": None,
    "algorithmVersion": "dashboard-1.1",
}


def to_records(rows) -> list[TxnRecord]:
    return [
        TxnRecord(d, t, D(a), SYSTEM_CATEGORIES_BY_SLUG[s].id if s else None) for d, t, a, s in rows
    ]


FIXTURE_A = to_records(FIXTURE_A_ROWS)
FIXTURE_B = to_records(FIXTURE_A_ROWS + FIXTURE_B_EXTRA_ROWS)


def rec(d, t, amount, slug=None, category_id=None):
    cid = SYSTEM_CATEGORIES_BY_SLUG[slug].id if slug else category_id
    return TxnRecord(d, t, D(amount), cid)


# ---------- windows --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("as_of", "start"),
    [
        (date(2026, 11, 20), date(2026, 6, 1)),
        (date(2027, 1, 15), date(2026, 8, 1)),  # crosses the year boundary
        (date(2026, 6, 1), date(2026, 1, 1)),
    ],
)
def test_fetch_window_is_current_plus_five_previous_months(as_of, start):
    assert fetch_window(as_of) == (start, as_of)


@pytest.mark.parametrize(
    ("as_of", "expected"),
    [
        (date(2026, 11, 20), (date(2026, 10, 1), date(2026, 10, 20))),
        (date(2027, 3, 31), (date(2027, 2, 1), date(2027, 2, 28))),
        (date(2028, 3, 31), (date(2028, 2, 1), date(2028, 2, 29))),  # leap year
        (date(2027, 1, 15), (date(2026, 12, 1), date(2026, 12, 15))),  # January -> December
        (date(2026, 11, 1), (date(2026, 10, 1), date(2026, 10, 1))),  # 1st of the month
    ],
)
def test_comparison_window(as_of, expected):
    assert comparison_window(as_of) == expected


@pytest.mark.parametrize(
    ("current", "previous", "expected"),
    [
        ("100.00", None, None),
        ("100.00", "0.00", None),
        ("100.00", "100.00", D("0.0000")),
        ("350.00", "100.00", D("2.5000")),  # +250 % can exceed 1
        ("2146.40", "2410.15", D("-0.1094")),
        ("1572.00", "1180.00", D("0.3322")),
    ],
)
def test_change_ratio(current, previous, expected):
    assert change_ratio(D(current), D(previous) if previous else None) == expected


# ---------- Fixture A: the contract example ---------------------------------------------


def test_fixture_a_this_month_hand_checked():
    r = build_dashboard(FIXTURE_A, AS_OF, LOOKUP)
    t = r.this_month
    assert r.month == date(2026, 11, 1)
    assert t.income == D("120000.00")
    # 32,500 + 28,000 + 2,146.40 + 1,572 + 1,299 (the SIP is not an expense)
    assert t.expenses == D("65517.40")
    assert t.investments == D("15000.00")
    assert t.net_savings == D("54482.60")  # netSurplusThisMonth: investments NOT subtracted
    assert t.savings_rate == D("0.4540")  # 54,482.60 / 1,20,000 = 0.454018...


def test_fixture_a_cashflow():
    rows = build_dashboard(FIXTURE_A, AS_OF, LOOKUP).cashflow
    assert len(rows) == CASHFLOW_MONTHS
    assert [(m.month.strftime("%Y-%m"), m.totals.income, m.totals.expenses) for m in rows] == [
        ("2026-06", D("120000.00"), D("96964.32")),
        ("2026-07", D("120000.00"), D("89980.95")),
        ("2026-08", D("120000.00"), D("90040.75")),
        ("2026-09", D("120000.00"), D("96052.15")),
        ("2026-10", D("120000.00"), D("101098.57")),  # SIP on 10 Oct not included
        ("2026-11", D("120000.00"), D("65517.40")),
    ]


def test_fixture_a_categories_and_changes():
    cats = build_dashboard(FIXTURE_A, AS_OF, LOOKUP).categories
    assert [(c.name, c.amount, c.share, c.change_vs_last_month) for c in cats] == [
        ("Loan EMI", D("32500.00"), D("0.4960"), D("0.0000")),
        ("Rent", D("28000.00"), D("0.4274"), D("0.0000")),
        ("Groceries", D("2146.40"), D("0.0328"), D("-0.1094")),
        ("Food Delivery", D("1572.00"), D("0.0240"), D("0.3322")),
        ("Shopping", D("1299.00"), D("0.0198"), None),  # 25 Oct is outside 1-20 Oct
    ]


# ---------- Fixture B: classification ---------------------------------------------------


def cashflow_view(result):
    """Only the fields the API exposes in `cashflow`: month, income, expenses."""
    return [(m.month, m.totals.income, m.totals.expenses) for m in result.cashflow]


def test_fixture_b_investments_and_transfers_classified_once():
    a = build_dashboard(FIXTURE_A, AS_OF, LOOKUP)
    b = build_dashboard(FIXTURE_B, AS_OF, LOOKUP)
    # Explicit figures
    assert a.this_month.investments == D("15000.00")  # SIP only
    assert b.this_month.investments == D("20000.00")  # SIP 15,000 + stocks 5,000
    assert b.this_month.transfers == D("12000.00")  # credit-card bill payment
    assert b.this_month.expenses == D("65517.40")
    # Everything the API derives from income/expenses is identical to Fixture A
    assert b.this_month.income == a.this_month.income
    assert b.this_month.expenses == a.this_month.expenses
    assert b.this_month.net_savings == a.this_month.net_savings == D("54482.60")
    assert b.this_month.savings_rate == a.this_month.savings_rate == D("0.4540")
    assert cashflow_view(b) == cashflow_view(a)
    assert b.categories == a.categories
    # The difference lives only in the internal investment/transfer totals (not exposed in
    # cashflow): November investments 20,000 vs 15,000, transfers 12,000 vs 0.
    nov_a, nov_b = a.cashflow[-1].totals, b.cashflow[-1].totals
    assert (nov_a.investments, nov_b.investments) == (D("15000.00"), D("20000.00"))
    assert (nov_a.transfers, nov_b.transfers) == (D("0.00"), D("12000.00"))


def test_transfer_with_investment_category_is_not_an_investment():
    sneaky = [*FIXTURE_B, rec(date(2026, 11, 4), TRF, "7000.00", "sip_mutual_funds")]
    t = build_dashboard(sneaky, AS_OF, LOOKUP).this_month
    assert t.investments == D("20000.00")
    assert t.transfers == D("19000.00")
    assert t.expenses == D("65517.40")


def test_every_rupee_lands_in_exactly_one_bucket():
    month = [r for r in FIXTURE_B if r.txn_date >= date(2026, 11, 1)]
    t = compute_totals(month)
    assert t.income + t.expenses + t.investments + t.transfers == sum(r.amount for r in month)


# ---------- surplus, rate and cashflow edge cases ---------------------------------------


def test_negative_surplus_and_rate():
    records = [rec(date(2026, 11, 1), INC, "50000.00"), rec(date(2026, 11, 2), EXP, "65000.00")]
    t = build_dashboard(records, AS_OF, LOOKUP).this_month
    assert t.net_savings == D("-15000.00")
    assert t.savings_rate == D("-0.3000")


def test_zero_income_rate_is_none_and_investments_never_reduce_surplus():
    records = [rec(date(2026, 11, 2), EXP, "500.00"), rec(date(2026, 11, 3), INV, "9000.00")]
    t = build_dashboard(records, AS_OF, LOOKUP).this_month
    assert t.savings_rate is None
    assert t.net_savings == D("-500.00")  # not -9,500


def test_month_with_only_a_sip_has_zero_cashflow_expenses():
    rows = build_dashboard([rec(date(2026, 9, 10), INV, "15000.00")], AS_OF, LOOKUP).cashflow
    sept = next(m for m in rows if m.month == date(2026, 9, 1))
    assert sept.totals.expenses == D("0.00")
    assert sept.totals.investments == D("15000.00")


def test_cashflow_across_year_boundary_and_gap_months():
    as_of = date(2027, 1, 15)
    records = [rec(date(2026, 9, 1), INC, "100.00"), rec(date(2027, 1, 2), EXP, "40.00")]
    rows = build_dashboard(records, as_of, LOOKUP).cashflow
    assert [m.month.strftime("%Y-%m") for m in rows] == [
        "2026-08", "2026-09", "2026-10", "2026-11", "2026-12", "2027-01",
    ]  # fmt: skip
    assert rows[0].totals.income == D("0.00")
    assert rows[1].totals.income == D("100.00")
    assert rows[5].totals.expenses == D("40.00")


def test_records_outside_the_window_are_ignored():
    records = [
        rec(date(2026, 5, 31), EXP, "999.00", "groceries"),  # before the window
        rec(date(2026, 11, 21), EXP, "777.00", "groceries"),  # after as_of
        rec(date(2026, 11, 20), EXP, "100.00", "groceries"),  # on as_of: included
    ]
    r = build_dashboard(records, AS_OF, LOOKUP)
    assert r.this_month.expenses == D("100.00")
    assert sum(m.totals.expenses for m in r.cashflow) == D("100.00")


# ---------- categories -----------------------------------------------------------------


def test_categories_expenses_only_sorted_with_uncategorised_bucket():
    records = [
        rec(date(2026, 11, 2), EXP, "300.00"),  # no category
        rec(date(2026, 11, 3), EXP, "200.00", category_id=None),
        rec(date(2026, 11, 4), EXP, "900.00", "rent"),
        rec(date(2026, 11, 5), INV, "5000.00", "sip_mutual_funds"),
        rec(date(2026, 11, 6), TRF, "4000.00", "self_transfer"),
        rec(date(2026, 11, 7), INC, "8000.00", "salary"),
    ]
    cats = build_dashboard(records, AS_OF, LOOKUP).categories
    assert [(c.name, c.category_id, c.amount) for c in cats] == [
        ("Rent", SYSTEM_CATEGORIES_BY_SLUG["rent"].id, D("900.00")),
        ("Uncategorised", None, D("500.00")),
    ]


def test_unknown_category_ids_are_grouped_as_uncategorised():
    import uuid

    records = [rec(date(2026, 11, 2), EXP, "50.00", category_id=uuid.uuid4())]
    (only,) = build_dashboard(records, AS_OF, LOOKUP).categories
    assert only.category_id is None and only.name == "Uncategorised"


def test_shares_are_each_between_0_and_1_and_sum_approximately_to_1():
    cats = build_dashboard(FIXTURE_A, AS_OF, LOOKUP).categories
    assert all(D("0") <= c.share <= D("1") for c in cats)
    assert all(c.share == c.share.quantize(D("0.0001")) for c in cats)
    # Contract promises "approximately 1", never exact.
    assert abs(sum(c.share for c in cats) - 1) <= D("0.0001") * len(cats)


def test_change_null_when_category_new_this_month():
    records = [rec(date(2026, 11, 3), EXP, "1299.00", "shopping")]
    (only,) = build_dashboard(records, AS_OF, LOOKUP).categories
    assert only.change_vs_last_month is None


def test_change_uses_clamped_window_on_31st():
    as_of = date(2027, 3, 31)
    records = [
        rec(date(2027, 2, 28), EXP, "100.00", "groceries"),  # inside 1-28 Feb
        rec(date(2027, 3, 31), EXP, "150.00", "groceries"),
    ]
    (only,) = build_dashboard(records, as_of, LOOKUP).categories
    assert only.change_vs_last_month == D("0.5000")


def test_change_january_compares_with_december():
    as_of = date(2027, 1, 15)
    records = [
        rec(date(2026, 12, 10), EXP, "200.00", "groceries"),
        rec(date(2026, 12, 20), EXP, "999.00", "groceries"),  # after 15 Dec: excluded
        rec(date(2027, 1, 5), EXP, "100.00", "groceries"),
    ]
    (only,) = build_dashboard(records, as_of, LOOKUP).categories
    assert only.change_vs_last_month == D("-0.5000")


def test_change_on_first_of_month_uses_only_day_one():
    as_of = date(2026, 11, 1)
    records = [
        rec(date(2026, 10, 1), EXP, "100.00", "groceries"),
        rec(date(2026, 10, 2), EXP, "500.00", "groceries"),  # excluded
        rec(date(2026, 11, 1), EXP, "300.00", "groceries"),
    ]
    (only,) = build_dashboard(records, as_of, LOOKUP).categories
    assert only.change_vs_last_month == D("2.0000")


# ---------- empty state and determinism -------------------------------------------------


def test_brand_new_user():
    r = build_dashboard([], AS_OF, LOOKUP)
    t = r.this_month
    assert (t.income, t.expenses, t.investments) == (D("0.00"), D("0.00"), D("0.00"))
    assert t.net_savings == D("0.00")
    assert t.savings_rate is None
    assert len(r.cashflow) == 6
    assert all(m.totals.income == m.totals.expenses == D("0.00") for m in r.cashflow)
    assert r.categories == []


def test_order_of_records_does_not_matter():
    shuffled = FIXTURE_B[:]
    random.Random(7).shuffle(shuffled)  # noqa: S311  (deterministic test shuffle)
    assert build_dashboard(shuffled, AS_OF, LOOKUP) == build_dashboard(FIXTURE_B, AS_OF, LOOKUP)
