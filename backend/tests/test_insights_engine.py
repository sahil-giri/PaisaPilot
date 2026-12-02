"""M3 insights engine: periods, month-on-month, unusual expenses and leaks (hand-checked)."""

import uuid
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.engines import insights as ins
from app.engines.analytics import CategoryInfo
from app.engines.recurring import amount_change
from app.models.enums import Frequency, PaymentMode, TxnType
from tests.ledger import new_id, txn

FOOD, GROC, RENT, SHOP, FEES = new_id(), new_id(), new_id(), new_id(), new_id()
CATS = {
    FOOD: CategoryInfo("food_delivery", "Food Delivery", "Food"),
    GROC: CategoryInfo("groceries", "Groceries", "Food"),
    RENT: CategoryInfo("rent", "Rent", "Housing"),
    SHOP: CategoryInfo("shopping", "Shopping", "Shopping"),
    FEES: CategoryInfo("bank_charges", "Fees & Charges", "Other"),
}
NOV, AS_OF = date(2026, 11, 1), date(2026, 12, 2)


# ---------- periods ----------


def test_past_month_compares_with_the_whole_previous_month():
    p = ins.periods(date(2026, 2, 1), date(2026, 12, 2))
    assert (p.start, p.end, p.previous_start, p.previous_end, p.is_partial) == (
        date(2026, 2, 1),
        date(2026, 2, 28),
        date(2026, 1, 1),
        date(2026, 1, 31),
        False,
    )


def test_current_month_compares_the_same_days_and_clamps_short_months():
    p = ins.periods(date(2026, 3, 1), date(2026, 3, 31))
    assert (p.start, p.end, p.previous_start, p.previous_end, p.is_partial) == (
        date(2026, 3, 1),
        date(2026, 3, 31),
        date(2026, 2, 1),
        date(2026, 2, 28),
        True,
    )


# ---------- month-on-month ----------


def spend(category, d, amount):
    return txn(d, amount, "M", category_id=category)


def test_compare_spending_by_category():
    records = [
        spend(FOOD, date(2026, 10, 5), "4000.00"),
        spend(FOOD, date(2026, 11, 5), "5000.00"),
        spend(GROC, date(2026, 11, 6), "600.00"),
        spend(RENT, date(2026, 10, 1), "28000.00"),
        spend(RENT, date(2026, 11, 1), "28000.00"),
        spend(SHOP, date(2026, 10, 9), "3000.00"),
        txn(date(2026, 11, 7), "120000.00", "Acme", TxnType.INCOME),  # not spending
        txn(date(2026, 11, 8), "15000.00", "AMC", TxnType.INVESTMENT),
        txn(date(2026, 11, 9), "9000.00", "Card", TxnType.TRANSFER),
    ]
    c = ins.compare_spending(records, NOV, AS_OF, CATS)
    assert (c.total, c.previous_total, c.change, c.change_ratio) == (
        D("33600.00"),
        D("35000.00"),
        D("-1400.00"),
        D("-0.0400"),
    )
    rows = {r.name: r for r in c.categories}
    assert (rows["Food Delivery"].change, rows["Food Delivery"].change_ratio) == (
        D("1000.00"),
        D("0.2500"),
    )
    assert rows["Groceries"].is_new and rows["Groceries"].change_ratio is None
    assert (rows["Shopping"].amount, rows["Shopping"].change_ratio) == (D("0.00"), D("-1.0000"))
    assert rows["Rent"].change == 0
    assert [r.name for r in c.increases] == ["Food Delivery", "Groceries"]
    assert [r.name for r in c.decreases] == ["Shopping"]


def test_mover_threshold_is_500_rupees():
    records = [spend(FOOD, date(2026, 10, 5), "1000.00"), spend(FOOD, date(2026, 11, 5), "1499.99")]
    assert ins.compare_spending(records, NOV, AS_OF, CATS).increases == []
    records[1] = spend(FOOD, date(2026, 11, 5), "1500.00")
    assert len(ins.compare_spending(records, NOV, AS_OF, CATS).increases) == 1


def test_empty_data():
    c = ins.compare_spending([], NOV, AS_OF, CATS)
    assert (c.total, c.change_ratio, c.categories) == (D("0.00"), None, [])


# ---------- unusual expenses ----------


def food_history(amounts, last=date(2026, 11, 1), category=FOOD):
    return [
        txn(last - timedelta(days=10 * i), a, "Swiggy", category_id=category)
        for i, a in enumerate(amounts)
    ]


def unusual(records):
    return ins.unusual_expenses(records, NOV, date(2026, 11, 30), CATS)


def test_outlier_is_flagged_with_explanation():
    big = txn(date(2026, 11, 15), "1800.00", "Swiggy", category_id=FOOD)
    [u] = unusual(
        [*food_history(["400.00", "450.00", "500.00", "550.00", "600.00", "650.00"]), big]
    )
    assert (u.typical_amount, u.times_typical, u.score, u.rule) == (
        D("525.00"),
        D("3.4"),
        D("11.47"),
        "robust_z",
    )
    assert u.history_count == 6 and u.transaction_id == big.id
    assert u.explanation == (
        "₹1,800.00 at Swiggy on 15 Nov 2026 is 3.4x your typical Food Delivery spend of "
        "₹525.00 (6 Food Delivery payments in the previous 180 days)."
    )


@pytest.mark.parametrize(
    "history,amount",
    [
        (["400.00", "450.00", "500.00", "550.00", "600.00", "650.00"], "1000.00"),  # +475 only
        (["200.00", "600.00", "1000.00", "1400.00", "1800.00", "2200.00"], "2000.00"),  # z 0.90
        (["400.00", "450.00", "500.00", "550.00"], "5000.00"),  # 4 past payments: too few
        # tight history (z 4.06) but only 1.5x typical: a big grocery shop, not unusual
        (["1794.53", "2061.97", "2221.30", "2383.20", "2408.02", "2639.89"], "3342.47"),
    ],
)
def test_normal_spikes_are_not_flagged(history, amount):
    records = [*food_history(history), txn(date(2026, 11, 15), amount, "Swiggy", category_id=FOOD)]
    assert unusual(records) == []


def test_regular_spending_rule():
    history = food_history(["299.00"] * 5)
    [u] = unusual([*history, txn(date(2026, 11, 15), "899.00", "Swiggy", category_id=FOOD)])
    assert (u.rule, u.score, u.times_typical) == ("far_above_regular_spending", None, D("3.0"))
    assert unusual([*history, txn(date(2026, 11, 15), "850.00", "Swiggy", category_id=FOOD)]) == []


def test_recurring_and_old_history_are_ignored():
    history = food_history(["299.00"] * 5)
    linked = txn(
        date(2026, 11, 15), "5000.00", "Swiggy", category_id=FOOD, recurring_payment_id=uuid.uuid4()
    )
    assert unusual([*history, linked]) == []
    old = food_history(["299.00"] * 5, last=date(2026, 5, 1))  # more than 180 days before
    assert unusual([*old, txn(date(2026, 11, 15), "5000.00", "Swiggy", category_id=FOOD)]) == []


def test_only_the_month_is_scanned_and_uncategorised_is_skipped():
    history = food_history(["299.00"] * 5)
    outside = txn(date(2026, 12, 1), "5000.00", "Swiggy", category_id=FOOD)
    nocat = txn(date(2026, 11, 15), "5000.00", "Swiggy")
    assert unusual([*history, outside, nocat]) == []


# ---------- duplicate charges ----------

DAY = date(2026, 11, 14)


def charge(amount="1249.00", d=DAY, **kw):
    kw.setdefault("payment_mode", PaymentMode.UPI)
    return txn(d, amount, kw.pop("merchant", "Amazon"), **kw)


def dups(records):
    return ins.duplicate_leaks(records, NOV, date(2026, 11, 30))


def test_same_day_identical_charges_are_flagged_as_possible():
    a, b = charge(), charge()
    [leak] = dups([a, b])
    assert (leak.kind, leak.basis, leak.amount, leak.counts_toward_total) == (
        "duplicate",
        "possible_duplicate_charge",
        D("1249.00"),
        False,
    )
    assert set(leak.transaction_ids) == {a.id, b.id}
    assert leak.description == (
        "2 identical ₹1,249.00 payments to Amazon on 14 Nov 2026 (same account and payment "
        "mode). Check your bank statement; it may be a genuine repeat purchase."
    )


def test_three_identical_charges_mean_two_possible_extras():
    [leak] = dups([charge(), charge(), charge()])
    assert leak.amount == D("2498.00")


@pytest.mark.parametrize(
    "second",
    [
        {"reference": "UPI-2"},  # with the first's UPI-1: two different references
        {"account_id": "other"},
        {"payment_mode": PaymentMode.CREDIT_CARD},
        {"d": DAY + timedelta(days=1)},
        {"merchant": "Flipkart"},
        {"amount": "1249.50"},
        {"recurring_payment_id": "linked"},
    ],
)
def test_not_duplicates(second):
    first = charge(reference="UPI-1", account_id=None)
    kw = {"reference": None, **second}
    if kw.get("account_id") == "other":
        kw["account_id"] = uuid.uuid4()
    if kw.get("recurring_payment_id") == "linked":
        kw["recurring_payment_id"] = uuid.uuid4()
    assert dups([first, charge(**kw)]) == []


def test_reference_rules():
    assert len(dups([charge(reference="UPI-1"), charge(reference="UPI-1")])) == 1
    assert len(dups([charge(reference="UPI-1"), charge()])) == 1  # one has no reference


def test_small_amounts_merchantless_and_habits_are_not_flagged():
    assert dups([charge("199.99"), charge("199.99")]) == []
    assert dups([charge(merchant=None), charge(merchant=None)]) == []
    habit = [charge(d=DAY - timedelta(days=20)), charge(d=DAY - timedelta(days=40))]
    assert dups([*habit, charge(), charge()]) == []  # paid on 3 separate days in 60 days


def test_charges_outside_the_month_are_not_scanned():
    assert dups([charge(d=date(2026, 12, 1)), charge(d=date(2026, 12, 1))]) == []


# ---------- fees and price rises ----------


def test_fee_leak():
    fees = [
        txn(date(2026, 11, 3), "590.00", "HDFC", category_id=FEES),
        txn(date(2026, 11, 20), "590.00", "HDFC", category_id=FEES),
    ]
    leak = ins.fee_leak(
        [*fees, txn(date(2026, 10, 3), "590.00", "HDFC", category_id=FEES)],
        NOV,
        date(2026, 11, 30),
        FEES,
    )
    assert (leak.amount, leak.basis, leak.counts_toward_total, leak.id) == (
        D("1180.00"),
        "actual_cost",
        True,
        "fees:2026-11",
    )
    assert leak.description == (
        "₹1,180.00 in 2 bank charges (Fees & Charges category) between 1 Nov 2026 and 30 Nov 2026."
    )
    assert ins.fee_leak([], NOV, date(2026, 11, 30), FEES) is None


@pytest.mark.parametrize(
    "frequency,previous,latest,expected",
    [
        (Frequency.MONTHLY, "649.00", "799.00", "150.00"),
        (Frequency.WEEKLY, "500.00", "530.00", "130.00"),  # 30 x 52 / 12
        (Frequency.QUARTERLY, "3000.00", "3300.00", "100.00"),
        (Frequency.YEARLY, "1499.00", "1799.00", "25.00"),
    ],
)
def test_price_rise_monthly_equivalent(frequency, previous, latest, expected):
    change = amount_change(D(previous), D(latest))
    leak = ins.price_rise_leak("ref", "Netflix", change, frequency, date(2026, 11, 20), None)
    assert (leak.amount, leak.basis, leak.kind) == (
        D(expected),
        "actual_cost_change",
        "subscription",
    )


def test_price_rise_description_and_non_rises():
    leak = ins.price_rise_leak(
        "k",
        "Netflix",
        amount_change(D("649.00"), D("799.00")),
        Frequency.MONTHLY,
        date(2026, 11, 20),
        None,
    )
    assert leak.title == "Netflix price went up"
    assert leak.description == "₹649.00 → ₹799.00 since 20 Nov 2026: about ₹150.00 more a month."
    for previous, latest in (("799.00", "649.00"), ("649.00", "654.00")):  # drop, tiny change
        change = amount_change(D(previous), D(latest))
        assert ins.price_rise_leak("k", "N", change, Frequency.MONTHLY, NOV, None) is None
