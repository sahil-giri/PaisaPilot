"""M4 forecast engine: baseline, recurring flows, forecasts, confidence, backtest, balances,
daily projection (hand-checked INR, Decimal throughout)."""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest

from app.engines import forecast as fc
from app.engines.recurring import TrackedPayment
from app.models.enums import AccountType, Frequency, RecurringKind, TxnType
from tests.ledger import new_id, txn

AS_OF = date(2026, 12, 2)


def pay(name, txn_type, amount, day=1, frequency=Frequency.MONTHLY, start=date(2026, 1, 1), **kw):
    return TrackedPayment(
        id=new_id(),
        name=name,
        kind=RecurringKind.OTHER,
        txn_type=txn_type,
        amount=D(amount),
        frequency=frequency,
        start_date=start,
        day_of_month=day if frequency != Frequency.WEEKLY else None,
        merchant=name,
        **kw,
    )


SALARY = pay("Acme", TxnType.INCOME, "100000.00", 1)
RENT = pay("Landlord", TxnType.EXPENSE, "25000.00", 5)


def spend(d, amount, merchant="Shop", txn_type=TxnType.EXPENSE, **kw):
    return txn(d, amount, merchant, txn_type, **kw)


def history(variable=("10000.00", "12000.00", "30000.00")):
    """Sep-Nov: salary and rent (tracked) plus one variable expense a month."""
    out = []
    for month, amount in zip((9, 10, 11), variable, strict=True):
        out += [
            spend(
                date(2026, month, 1),
                "100000.00",
                "Acme",
                TxnType.INCOME,
                recurring_payment_id=SALARY.id,
            ),
            spend(date(2026, month, 5), "25000.00", "Landlord"),  # unlinked, strict match
            spend(date(2026, month, 15), amount),
        ]
    return out


# ---------- history and baseline ----------


def test_is_recurring():
    assert fc.is_recurring(spend(AS_OF, "1.00", recurring_payment_id=uuid.uuid4()), [])
    assert fc.is_recurring(spend(AS_OF, "26000.00", "Landlord"), [RENT])  # within 15%
    assert not fc.is_recurring(spend(AS_OF, "40000.00", "Landlord"), [RENT])
    assert not fc.is_recurring(spend(AS_OF, "25000.00", "Landlord"), [])


def test_variable_baseline_is_the_median_without_recurring_or_transfers():
    records = [*history(), spend(date(2026, 10, 9), "9000.00", "Card", TxnType.TRANSFER)]
    base = fc.variable_baseline(records, [date(2026, m, 1) for m in (9, 10, 11)], [SALARY, RENT])
    assert (base.income, base.expenses, base.investments) == (D("0.00"), D("12000.00"), D("0.00"))


def test_active_months_ignore_empty_months():
    records = [spend(date(2026, 10, 15), "1.00")]
    assert fc.active_months(records, fc.history_months(AS_OF)) == [date(2026, 10, 1)]
    assert fc.history_months(AS_OF) == [date(2026, 9, 1), date(2026, 10, 1), date(2026, 11, 1)]


def test_recurring_flows_by_type_and_frequency():
    sip = pay(
        "SIP", TxnType.INVESTMENT, "1000.00", frequency=Frequency.WEEKLY, start=date(2026, 1, 1)
    )  # 1 Jan 2026 is a Thursday: Jan 2027 has 4
    ended = pay("Old", TxnType.EXPENSE, "999.00", 3, end_date=date(2026, 12, 31))
    paused = pay("Gym", TxnType.EXPENSE, "1500.00", 7, is_active=False)
    flows = fc.recurring_flows(
        [SALARY, RENT, sip, ended, paused], date(2027, 1, 1), date(2027, 1, 31)
    )
    assert (flows.income, flows.expenses, flows.investments) == (
        D("100000.00"),
        D("25000.00"),
        D("4000.00"),
    )


# ---------- monthly forecast ----------


def test_forecast_months():
    hist, forecasts = fc.forecast_months(history(), [SALARY, RENT], AS_OF, 3)
    assert len(hist) == 3 and [f.month for f in forecasts] == [
        date(2027, 1, 1),
        date(2027, 2, 1),
        date(2027, 3, 1),
    ]
    jan = forecasts[0]
    assert (jan.total.income, jan.total.expenses) == (D("100000.00"), D("37000.00"))
    assert (jan.net_surplus, jan.cash_after_investments) == (D("63000.00"), D("63000.00"))
    assert jan.recurring.expenses == D("25000.00") and jan.variable.expenses == D("12000.00")


def test_forecast_without_history():
    hist, [f] = fc.forecast_months([], [SALARY], AS_OF, 1)
    assert hist == [] and f.variable == fc.Flows() and f.total.income == D("100000.00")


# ---------- confidence ----------


def test_confidence_high_with_all_checks():
    hist = fc.active_months(history(), fc.history_months(AS_OF))
    c = fc.confidence(history(), [SALARY, RENT], AS_OF, hist)
    assert c.level == "high" and all(x.met for x in c.checks)
    assert (
        c.checks[1].message
        == "Recurring payments covered 45% of last month's expenses (needs 40%)."
    )


def test_confidence_medium_and_low():
    records = history()
    hist = fc.active_months(records, fc.history_months(AS_OF))
    medium = fc.confidence(records, [RENT], AS_OF, hist)  # income untracked but regular (CV 0)
    assert medium.level == "high"  # CV 0 counts as regular income
    no_recurring = fc.confidence(records, [], AS_OF, hist)
    assert no_recurring.level == "medium"
    assert [x.code for x in no_recurring.checks if not x.met] == ["recurring_coverage"]
    low = fc.confidence([spend(date(2026, 11, 3), "500.00")], [], AS_OF, [date(2026, 11, 1)])
    assert low.level == "low"


def test_irregular_income_is_not_regular():
    records = [
        spend(date(2026, m, 1), a, "Client", TxnType.INCOME)
        for m, a in ((9, "50000.00"), (10, "150000.00"), (11, "90000.00"))
    ]
    hist = fc.active_months(records, fc.history_months(AS_OF))
    check = fc.confidence(records, [], AS_OF, hist).checks[2]
    assert not check.met and check.message.startswith("Monthly income varied by 42%")


# ---------- backtest ----------


def six_months(variable):
    """Jun-Nov with one variable expense each month."""
    return [spend(date(2026, 6 + i, 15), a) for i, a in enumerate(variable)]


def test_backtest_exact_wape():
    # Sep forecast = median(Jun..Aug) = 10000 vs 12000; Oct = median(Jul..Sep)= 11000 vs 8000;
    # Nov = median(Aug..Oct) = 11000 vs 10000 -> WAPE = (2000 + 3000 + 1000) / 30000 = 0.2
    acc = fc.backtest(
        six_months(["10000.00", "9000.00", "11000.00", "12000.00", "8000.00", "10000.00"]),
        [],
        AS_OF,
    )
    assert [(m.forecast, m.actual) for m in acc.months] == [
        (D("10000.00"), D("12000.00")),
        (D("11000.00"), D("8000.00")),
        (D("11000.00"), D("10000.00")),
    ]
    assert acc.expenses_wape == D("0.2000") and acc.reason is None
    assert acc.months[0].percentage_error == D("0.1667")


def test_backtest_zero_actuals_and_insufficient_history():
    income_only = [spend(date(2026, 6 + i, 1), "1000.00", "Acme", TxnType.INCOME) for i in range(6)]
    acc = fc.backtest(income_only, [], AS_OF)
    assert acc.expenses_wape is None and acc.reason == "no_actual_expenses"
    assert all(m.percentage_error is None for m in acc.months)
    assert fc.backtest(six_months(["1.00"] * 6)[-3:], [], AS_OF) is None  # Sep-Nov only


# ---------- balances ----------


def account(name, balance, as_of, kind=AccountType.SAVINGS, **kw):
    return fc.AccountSnapshot(new_id(), name, kind, D(balance) if balance else None, as_of, **kw)


def test_liquid_balance_per_account_catch_up():
    hdfc = account("HDFC", "50000.00", date(2026, 11, 20))
    sbi = account("SBI", "10000.00", date(2026, 11, 28))
    card = account("Card", "-5000.00", date(2026, 11, 20), AccountType.CREDIT_CARD)
    old = account("Old wallet", "100.00", date(2026, 10, 1), AccountType.WALLET)
    closed = account("Closed", "999.00", date(2026, 11, 1), is_active=False)
    nobal = account("Paytm", None, None, AccountType.WALLET)
    records = [
        spend(date(2026, 11, 25), "2000.00", account_id=hdfc.id),  # after HDFC's date
        spend(date(2026, 11, 25), "3000.00", account_id=sbi.id),  # before SBI's date: ignored
        spend(date(2026, 12, 1), "120000.00", "Acme", TxnType.INCOME, account_id=sbi.id),
        spend(date(2026, 12, 1), "9000.00", "Card", TxnType.TRANSFER, account_id=sbi.id),
        spend(date(2026, 11, 22), "700.00"),  # no account, after the oldest balance date
    ]
    b = fc.liquid_balance([hdfc, sbi, card, old, closed, nobal], records, AS_OF)
    assert [(a.name, a.balance_today, a.is_stale) for a in b.accounts] == [
        ("HDFC", D("48000.00"), False),
        ("SBI", D("121000.00"), False),
        ("Old wallet", D("100.00"), True),
    ]
    assert b.total == D("169100.00") and b.stale_count == 1
    assert b.accounts_without_balance == ["Paytm"] and b.unassigned_transaction_count == 1


def test_no_liquid_balance():
    b = fc.liquid_balance([account("Card", "-5000.00", AS_OF, AccountType.CREDIT_CARD)], [], AS_OF)
    assert b.total is None and b.accounts == []


# ---------- projection and threshold ----------


def test_daily_projection():
    base = fc.Flows(expenses=D("3100.00"))  # Rs 100 a day in a 31-day month
    p = fc.project(
        D("10000.00"),
        [pay("Acme", TxnType.INCOME, "50000.00", 5)],
        base,
        date(2026, 12, 3),
        date(2026, 12, 6),
    )
    assert [(d.day.day, d.inflow, d.outflow, d.balance) for d in p.days] == [
        (3, D("0.00"), D("100.00"), D("9900.00")),
        (4, D("0.00"), D("100.00"), D("9800.00")),
        (5, D("50000.00"), D("100.00"), D("59700.00")),
        (6, D("0.00"), D("100.00"), D("59600.00")),
    ]
    assert p.minimum.balance == D("9800.00") and p.first_below(D("9850.00")).day == date(
        2026, 12, 4
    )
    assert p.first_below(D("100.00")) is None


def test_projection_paise_per_day():
    p = fc.project(
        D("0.00"), [], fc.Flows(expenses=D("1000.00")), date(2027, 2, 1), date(2027, 2, 3)
    )
    assert [d.outflow for d in p.days] == [D("35.71")] * 3  # 1000 / 28, rounded half-up


@pytest.mark.parametrize(
    "average,expected", [("10000.00", "5000.00"), ("40000.00", "10000.00"), ("0", "5000.00")]
)
def test_default_threshold(average, expected):
    assert fc.default_threshold(D(average)) == D(expected)
