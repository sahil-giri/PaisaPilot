"""Analytics engine against hand-checked INR examples. No database involved."""

import uuid
from datetime import date
from decimal import Decimal

import pytest

from app.engines.analytics import (
    CategoryInfo,
    TxnRecord,
    allocate_shares,
    category_breakdown,
    compute_totals,
    monthly_trends,
    savings_rate,
    top_merchants,
)
from app.models.enums import TxnType
from app.models.system_categories import SYSTEM_CATEGORIES, SYSTEM_CATEGORIES_BY_SLUG

D = Decimal
I, E, V, T = TxnType.INCOME, TxnType.EXPENSE, TxnType.INVESTMENT, TxnType.TRANSFER  # noqa: E741
CATS = {c.id: CategoryInfo(c.slug, c.name, c.group) for c in SYSTEM_CATEGORIES}


def cid(slug):
    return SYSTEM_CATEGORIES_BY_SLUG[slug].id


def rec(amount, txn_type, slug=None, merchant=None, day=date(2026, 11, 1)):
    return TxnRecord(day, txn_type, D(amount), cid(slug) if slug else None, merchant)


# November 2026 for a fictional salaried professional (hand-computed below).
NOVEMBER = [
    rec("120000.00", I, "salary", "Acme Technologies Pvt Ltd"),
    rec("15000.00", I, "freelance", "Client Payment"),
    rec("28000.00", E, "rent", "Mr. Kumar (Landlord)"),
    rec("32500.00", E, "loan_emi", "Demo Bank Home Loan"),
    rec("4250.75", E, "groceries", "BigBasket"),
    rec("3180.25", E, "groceries", " bigbasket "),
    rec("649.00", E, "food_delivery", "Swiggy"),
    rec("482.50", E, "food_delivery", "Swiggy"),
    rec("2340.00", E, "electricity", None),
    rec("15000.00", V, "sip_mutual_funds", "Index Fund SIP"),
    rec("12000.00", T, "credit_card_payment", "Credit Card Bill"),
]


def test_totals_hand_checked():
    t = compute_totals(NOVEMBER)
    # income: 1,20,000 + 15,000
    assert t.income == D("135000.00")
    # expenses: 28,000 + 32,500 + 4,250.75 + 3,180.25 + 649 + 482.50 + 2,340
    assert t.expenses == D("71402.50")
    assert t.investments == D("15000.00")
    assert t.transfers == D("12000.00")
    # net savings = 1,35,000 - 71,402.50 (SIP is savings, not spending)
    assert t.net_savings == D("63597.50")
    # 63,597.50 / 1,35,000 = 0.471092... -> 0.4711 (47.11 %)
    assert t.savings_rate == D("0.4711")
    # cash left after investing: 63,597.50 - 15,000
    assert t.net_cash_flow == D("48597.50")


def test_transfers_never_change_income_or_expenses():
    with_transfer = compute_totals(NOVEMBER)
    without = compute_totals([r for r in NOVEMBER if r.txn_type != T])
    assert (with_transfer.income, with_transfer.expenses) == (without.income, without.expenses)
    assert with_transfer.savings_rate == without.savings_rate


def test_sip_is_not_counted_as_expense():
    t = compute_totals([rec("100000.00", I, "salary"), rec("25000.00", V, "sip_mutual_funds")])
    assert t.expenses == D("0.00")
    assert t.savings_rate == D("1.0000")
    assert t.net_cash_flow == D("75000.00")


@pytest.mark.parametrize(
    ("income", "expenses", "expected"),
    [
        ("0", "500", None),  # undefined, not 0
        ("50000", "65000", D("-0.3000")),  # overspending: negative
        ("30000", "10000", D("0.6667")),  # 0.66666... rounds half up
        ("80000", "80000", D("0.0000")),
        ("3", "2", D("0.3333")),
    ],
)
def test_savings_rate_edges(income, expenses, expected):
    assert savings_rate(D(income), D(expenses)) == expected


def test_empty_input():
    t = compute_totals([])
    assert t.income == t.expenses == D("0.00")
    assert t.savings_rate is None


def test_top_merchants():
    rows = top_merchants(NOVEMBER, limit=10)
    assert [(m.merchant, m.total_spent, m.transaction_count) for m in rows] == [
        ("Demo Bank Home Loan", D("32500.00"), 1),
        ("Mr. Kumar (Landlord)", D("28000.00"), 1),
        ("BigBasket", D("7431.00"), 2),  # "BigBasket" and " bigbasket " merged
        ("Swiggy", D("1131.50"), 2),
    ]
    # income, investments, transfers and merchant-less expenses are not "merchants"
    assert len(top_merchants(NOVEMBER, limit=2)) == 2


def test_category_breakdown_hand_checked():
    rows = category_breakdown(NOVEMBER, E, CATS)
    assert [(r.slug, r.total, r.transaction_count, r.share) for r in rows] == [
        ("loan_emi", D("32500.00"), 1, D("0.4552")),  # 0.455166
        ("rent", D("28000.00"), 1, D("0.3921")),  # 0.392143
        ("groceries", D("7431.00"), 2, D("0.1041")),  # 0.104072
        ("electricity", D("2340.00"), 1, D("0.0328")),  # 0.032772
        ("food_delivery", D("1131.50"), 2, D("0.0158")),  # 0.015847
    ]
    assert sum(r.share for r in rows) == D("1.0000")


def test_category_breakdown_by_other_types():
    inc = category_breakdown(NOVEMBER, I, CATS)
    assert [(r.slug, r.total) for r in inc] == [
        ("salary", D("120000.00")),
        ("freelance", D("15000.00")),
    ]
    assert [r.slug for r in category_breakdown(NOVEMBER, V, CATS)] == ["sip_mutual_funds"]


def test_uncategorised_and_unknown_categories_are_bucketed():
    rows = category_breakdown(
        [rec("300.00", E), TxnRecord(date(2026, 11, 2), E, D("200.00"), uuid.uuid4(), None)],
        E,
        CATS,
    )
    assert [(r.slug, r.category_id, r.total, r.transaction_count) for r in rows] == [
        ("uncategorised", None, D("500.00"), 2)
    ]
    assert rows[0].share == D("1.0000")


def test_percentages_always_sum_to_100():
    # Naive rounding gives 0.3333 x 3 = 0.9999
    assert allocate_shares([D("100"), D("100"), D("100")]) == [
        D("0.3334"),
        D("0.3333"),
        D("0.3333"),
    ]
    shares = allocate_shares([D("1"), D("1"), D("1"), D("1"), D("1"), D("1"), D("994")])
    assert sum(shares) == D("1.0000")
    assert all(s.as_tuple().exponent == -4 for s in shares)
    assert allocate_shares([]) == []


def test_monthly_trends_fill_gaps_and_cross_year():
    records = [
        rec("100000.00", I, "salary", day=date(2026, 11, 1)),
        rec("40000.00", E, "rent", day=date(2026, 11, 5)),
        rec("5000.00", V, "sip_mutual_funds", day=date(2026, 11, 10)),
        rec("90000.00", I, "salary", day=date(2027, 1, 1)),
        rec("99000.00", E, "shopping", day=date(2027, 1, 15)),
        rec("777.00", E, "shopping", day=date(2026, 9, 30)),  # outside the window
    ]
    rows = monthly_trends(records, end_month=date(2027, 1, 1), months=3)
    assert [r.month for r in rows] == [date(2026, 11, 1), date(2026, 12, 1), date(2027, 1, 1)]
    nov, dec, jan = (r.totals for r in rows)
    assert (nov.income, nov.expenses, nov.investments) == (
        D("100000.00"),
        D("40000.00"),
        D("5000.00"),
    )
    assert nov.savings_rate == D("0.6000")
    assert nov.net_cash_flow == D("55000.00")
    assert dec.income == dec.expenses == D("0.00") and dec.savings_rate is None
    assert jan.net_savings == D("-9000.00")
    assert jan.savings_rate == D("-0.1000")


def test_results_are_deterministic_regardless_of_input_order():
    a = category_breakdown(NOVEMBER, E, CATS)
    b = category_breakdown(list(reversed(NOVEMBER)), E, CATS)
    assert a == b
    assert top_merchants(NOVEMBER) == top_merchants(list(reversed(NOVEMBER)))
