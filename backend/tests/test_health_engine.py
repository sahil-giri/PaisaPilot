"""M5 health engine: each factor's boundaries, re-balancing, bands, recommendations and the
change from last month."""

from datetime import date
from decimal import Decimal as D

import pytest

from app.engines import health as h
from app.models.enums import TxnType
from tests.ledger import new_id, txn

AS_OF = date(2026, 12, 2)
ESS, DISC, EMI = new_id(), new_id(), new_id()


def month(m, income="100000", expenses="70000", investments="0", essential="20000", emi="0"):
    return h.Month(date(2026, m, 1), D(income), D(expenses), D(investments), D(essential), D(emi))


def inputs(records=(), cash=None, goal=None, target=6, budgets=None):
    return h.HealthInputs(
        records, frozenset({ESS, EMI}), EMI, cash, goal, target, budgets or (lambda m: [])
    )


# ---------- savings rate ----------


@pytest.mark.parametrize(
    "expenses,value,score",
    [
        ("70000", "0.3000", 100),
        ("85000", "0.1500", 50),
        ("100000", "0.0000", 0),
        ("120000", "-0.2000", 0),
        ("60000", "0.4000", 100),
    ],
)
def test_savings_rate(expenses, value, score):
    f = h.savings_rate([month(9, expenses=expenses)] * 3)
    assert (f.value, f.score, f.weight) == (D(value), score, 25)


def test_savings_rate_missing_without_income():
    f = h.savings_rate([month(9, income="0")])
    assert (f.score, f.missing_reason) == (None, "no_income") and f.recommendation
    assert h.savings_rate([]).score is None


# ---------- emergency fund ----------


def test_emergency_fund_from_balances_and_target():
    recent = [month(9), month(10), month(11)]
    full = h.emergency_fund(recent, inputs(cash=D("120000.00")))
    assert (full.value, full.score, full.recommendation) == (D("6.0"), 100, None)
    half = h.emergency_fund(recent, inputs(cash=D("120000.00"), target=12))
    assert (half.value, half.score) == (D("6.0"), 50)
    assert half.recommendation.startswith(
        "Build cash to cover 12 months of essential spending (about ₹2,40,000.00)"
    )


def test_emergency_fund_goal_fallback_and_missing():
    recent = [month(9)]
    f = h.emergency_fund(recent, inputs(goal=D("60000.00")))
    assert (f.value, f.score) == (D("3.0"), 50) and "emergency-fund goal" in f.note
    assert h.emergency_fund(recent, inputs()).missing_reason == "no_balance"
    no_essential = h.emergency_fund([month(9, essential="0")], inputs(cash=D("1000")))
    assert no_essential.missing_reason == "no_essential_spending"
    overdrawn = h.emergency_fund(recent, inputs(cash=D("-500.00")))
    assert overdrawn.score == 0


# ---------- EMI burden ----------


@pytest.mark.parametrize(
    "emi,score",
    [("0", 100), ("20000", 100), ("35000", 50), ("50000", 0), ("60000", 0), ("27100", 76)],
)
def test_emi_burden(emi, score):
    f = h.emi_burden([month(9, emi=emi)] * 3)
    assert f.score == score and h.EMI_NOTE in f.note


def test_emi_burden_missing_without_income():
    f = h.emi_burden([month(9, income="0")])
    assert f.score is None and f.note == h.EMI_NOTE


# ---------- budgets, stability, investments ----------


def test_budget_adherence():
    budgets = [(D("5000"), D("4000")), (D("3000"), D("3500")), (D("2000"), D("2000"))]
    f = h.budget_adherence(budgets, date(2026, 11, 1))
    assert (f.value, f.score) == (D("0.6667"), 67)
    assert f.note == "You kept 2 of 3 budgets in Nov 2026."
    assert f.recommendation.startswith("1 of 3 budgets were exceeded in Nov 2026")
    assert h.budget_adherence([], date(2026, 11, 1)).missing_reason == "no_budgets"


@pytest.mark.parametrize(
    "expenses,score",
    [(("95000", "105000", "100000"), 100), (("70000", "100000", "130000"), 52)],
)
def test_spending_stability(expenses, score):
    assert h.spending_stability([month(9, expenses=e) for e in expenses]).score == score


def test_stability_and_investments_need_three_months():
    two = [month(9), month(10)]
    assert h.spending_stability(two).missing_reason == "insufficient_history"
    assert h.investment_consistency(two).missing_reason == "insufficient_history"


def test_investment_consistency():
    months = [month(6 + i, investments="5000" if i % 2 else "0") for i in range(6)]
    f = h.investment_consistency(months)
    assert (f.value, f.score) == (
        D("0.5000"),
        50,
    ) and f.note == "You invested in 3 of the last 6 months."


# ---------- combining ----------


def factor(fid, score):
    return h.Factor(fid, fid, h.WEIGHTS[fid], score, None, "", "", None, None)


def test_combine_rebalances_over_available_factors():
    factors = [
        factor("savings_rate", 100),
        factor("emergency_fund", 50),
        factor("emi_burden", None),
        factor("budget_adherence", 80),
        factor("spending_stability", None),
        factor("investment_consistency", None),
    ]
    assert h.combine(factors) == 78  # (2500 + 1000 + 1200) / 60 = 78.33


def test_combine_rounds_half_up_and_needs_three_factors():
    half = [
        factor("savings_rate", 51),
        factor("budget_adherence", 50),
        factor("spending_stability", 50),
    ]
    assert h.combine(half) == 51  # (1275 + 750 + 500) / 50 = 50.5
    assert h.combine(half[:2]) is None


@pytest.mark.parametrize(
    "score,band",
    [
        (100, "strong"),
        (80, "strong"),
        (79, "steady"),
        (60, "steady"),
        (59, "fragile"),
        (40, "fragile"),
        (39, "critical"),
        (0, "critical"),
    ],
)
def test_bands(score, band):
    assert h.band(score) == band


def test_recommendation_only_below_70():
    good = h.savings_rate([month(9, expenses="70000")])
    weak = h.savings_rate([month(9, expenses="85000")])
    assert good.recommendation is None and weak.recommendation


# ---------- end to end ----------


def ledger():
    """Jun-Nov: salary 1,00,000; rent 20,000 (essential); EMI 15,000; shopping varying;
    an SIP of 10,000 every month except August."""
    out = []
    for i, shopping in enumerate(("30000", "34000", "28000", "32000", "30000", "31000")):
        m = 6 + i
        out += [
            txn(date(2026, m, 1), "100000.00", "Acme", TxnType.INCOME),
            txn(date(2026, m, 5), "20000.00", "Landlord", category_id=ESS),
            txn(date(2026, m, 7), "15000.00", "Bank", category_id=EMI),
            txn(date(2026, m, 15), f"{shopping}.00", "Store", category_id=DISC),
        ]
        if m != 8:
            out.append(txn(date(2026, m, 10), "10000.00", "AMC", TxnType.INVESTMENT))
    return out


def test_health_end_to_end():
    budgets = {
        date(2026, 11, 1): [(D("30000"), D("31000"))],
        date(2026, 10, 1): [(D("35000"), D("32000"))],
    }
    result = h.health(
        inputs(ledger(), cash=D("350000.00"), budgets=lambda m: budgets.get(m, [])), AS_OF
    )
    f = h.by_id(result)
    # Sep-Nov: income 3,00,000; expenses 63,000 + 67,000 + 66,000 = 1,96,000 -> 34%
    assert f["savings_rate"].value == D("0.3400") and f["savings_rate"].score == 100
    assert f["emergency_fund"].value == D("10.0") and f["emergency_fund"].score == 100
    assert f["emi_burden"].value == D("0.1500") and f["emi_burden"].score == 100
    assert f["budget_adherence"].score == 0  # Nov: the one budget was exceeded
    assert f["investment_consistency"].score == 83  # 5 of 6 months
    assert result.score is not None and result.band is not None and result.missing == []
    total = sum(result.contribution(x) for x in result.factors)
    assert abs(total - result.score) <= 1
    # last month's comparable score had budget adherence 100 (October budget kept)
    assert result.change_from_last_month is not None and result.change_from_last_month < 0


def test_no_data_gives_no_score():
    result = h.health(inputs(), AS_OF)
    assert (result.score, result.band, result.change_from_last_month) == (None, None, None)
    assert len(result.missing) == 6
