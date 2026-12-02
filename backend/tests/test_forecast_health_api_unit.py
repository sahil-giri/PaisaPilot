"""/api/v1/forecast, /forecast/cashflow and /health-score over HTTP. No database: the
shared loader and the health loaders are replaced with in-memory data."""

import uuid
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from app.api.deps import get_current_user
from app.db.session import get_db
from app.engines import forecast as fc
from app.engines.recurring import TrackedPayment
from app.main import app
from app.models.enums import AccountType, Frequency, GoalStatus, GoalType, RecurringKind, TxnType
from app.models.system_categories import SYSTEM_CATEGORIES_BY_SLUG
from app.services import forecast as forecast_svc
from app.services import health as health_svc
from tests.ledger import txn

USER = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
AS_OF = date(2026, 12, 2)
SAVINGS = uuid.uuid4()
CAT = {s: c.id for s, c in SYSTEM_CATEGORIES_BY_SLUG.items()}
SALARY = TrackedPayment(
    uuid.uuid4(),
    "Salary",
    RecurringKind.SALARY,
    TxnType.INCOME,
    D("100000.00"),
    Frequency.MONTHLY,
    date(2026, 1, 1),
    1,
    merchant="Acme",
)
RENT = TrackedPayment(
    uuid.uuid4(),
    "Rent",
    RecurringKind.RENT,
    TxnType.EXPENSE,
    D("25000.00"),
    Frequency.MONTHLY,
    date(2026, 1, 5),
    5,
    merchant="Landlord",
)


def ledger():
    out = []
    for m in range(6, 12):
        out += [
            txn(
                date(2026, m, 1),
                "100000.00",
                "Acme",
                TxnType.INCOME,
                recurring_payment_id=SALARY.id,
            ),
            txn(
                date(2026, m, 5),
                "25000.00",
                "Landlord",
                category_id=CAT["rent"],
                recurring_payment_id=RENT.id,
            ),
            txn(date(2026, m, 7), "15000.00", "Bank", category_id=CAT["loan_emi"]),
            txn(date(2026, m, 15), "12000.00", "Store", category_id=CAT["groceries"]),
            txn(date(2026, m, 10), "10000.00", "AMC", TxnType.INVESTMENT),
        ]
    return out


def finance(balance="80000.00", threshold=None, records=None, tracked=None):
    accounts = [
        fc.AccountSnapshot(
            SAVINGS,
            "Salary Account",
            AccountType.SAVINGS,
            D(balance) if balance else None,
            date(2026, 12, 1) if balance else None,
        )
    ]
    profile = SimpleNamespace(
        low_balance_threshold=D(threshold) if threshold else None, emergency_fund_target_months=6
    )
    return forecast_svc.FinanceData(
        AS_OF,
        ledger() if records is None else records,
        [SALARY, RENT] if tracked is None else tracked,
        accounts,
        profile,
    )


class _User:
    id = USER


@pytest.fixture
def env(client, monkeypatch):
    state = {"data": finance(), "calls": [], "budgets": [], "goals": []}

    def load(db, user_id, as_of, months=6):
        state["calls"].append((user_id, months))
        return state["data"]

    monkeypatch.setattr(forecast_svc, "load_finance", load)
    monkeypatch.setattr(forecast_svc, "today_ist", lambda: AS_OF)
    monkeypatch.setattr(health_svc, "load_finance", load)
    monkeypatch.setattr(health_svc, "today_ist", lambda: AS_OF)
    monkeypatch.setattr(
        health_svc,
        "_essential_categories",
        lambda db, u: frozenset({CAT["rent"], CAT["groceries"], CAT["loan_emi"]}),
    )
    monkeypatch.setattr(health_svc, "_emergency_goals", lambda db, u: state["goals"])
    monkeypatch.setattr(health_svc, "_budget_rows", lambda db, u, a: state["budgets"])
    app.dependency_overrides[get_current_user] = lambda: _User()
    app.dependency_overrides[get_db] = lambda: None
    yield client, state
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


# ---------- /forecast ----------


def test_forecast_three_months(env):
    client, state = env
    r = client.get("/api/v1/forecast")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["horizonMonths"], body["algorithmVersion"]) == (3, "forecast-1.0")
    assert body["historyMonths"] == ["2026-09", "2026-10", "2026-11"]
    jan = body["forecasts"][0]
    assert list(jan) == [
        "month",
        "income",
        "expenses",
        "investments",
        "netSurplus",
        "cashAfterInvestments",
        "recurring",
        "variable",
        "projectedClosingBalance",
    ]
    # recurring: salary 1,00,000, rent 25,000; variable: EMI 15,000 + groceries 12,000 + SIP 10,000
    assert (jan["month"], jan["income"], jan["expenses"], jan["investments"]) == (
        "2027-01",
        "100000.00",
        "52000.00",
        "10000.00",
    )
    assert (jan["netSurplus"], jan["cashAfterInvestments"]) == ("48000.00", "38000.00")
    assert jan["recurring"] == {
        "income": "100000.00",
        "expenses": "25000.00",
        "investments": "0.00",
    }
    assert body["confidence"]["level"] == "high"
    assert body["accuracy"]["expensesWape"] == 0.0 and body["accuracy"]["monthsEvaluated"] == 3
    assert body["accuracyUnavailableReason"] is None
    assert body["balance"]["startingBalance"] == "80000.00"
    assert jan["projectedClosingBalance"] is not None and body["disclaimer"]
    assert state["calls"] == [(USER, 6)]


def test_forecast_without_balance_or_history(env):
    client, state = env
    state["data"] = finance(balance=None, records=[], tracked=[])
    body = client.get("/api/v1/forecast?months=1").json()
    [only] = body["forecasts"]
    assert only["projectedClosingBalance"] is None and only["expenses"] == "0.00"
    assert body["historyMonths"] == [] and body["confidence"]["level"] == "low"
    assert (body["accuracy"], body["accuracyUnavailableReason"]) == (None, "insufficient_history")
    assert body["balance"]["accountsWithoutBalance"] == ["Salary Account"]
    assert body["alerts"] == []


def test_forecast_low_balance_alerts(env):
    client, state = env
    state["data"] = finance(balance="1000.00", threshold="20000.00")
    alerts = client.get("/api/v1/forecast").json()["alerts"]
    codes = [a["code"] for a in alerts]
    assert codes == ["NEGATIVE_BALANCE_PROJECTED", "LOW_BALANCE_PROJECTED"]
    assert alerts[1]["details"]["threshold"] == "20000.00"


@pytest.mark.parametrize("months", ["0", "4", "x"])
def test_forecast_months_range(env, months):
    client, _ = env
    assert client.get(f"/api/v1/forecast?months={months}").status_code == 422


# ---------- /forecast/cashflow ----------


def test_cashflow_requires_a_balance(env):
    client, state = env
    state["data"] = finance(balance=None)
    r = client.get("/api/v1/forecast/cashflow")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "BALANCE_REQUIRED"
    assert r.json()["error"]["details"] == {"accountsWithoutBalance": ["Salary Account"]}


def test_cashflow_daily_projection_and_profile_threshold(env):
    client, state = env
    state["data"] = finance(threshold="60000.00")
    r = client.get("/api/v1/forecast/cashflow?days=10")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["days"], len(body["daily"])) == (10, 10)
    assert body["daily"][0]["date"] == "2026-12-03" and body["daily"][-1]["date"] == "2026-12-12"
    assert (body["startingBalance"], body["thresholdSource"], body["lowBalanceThreshold"]) == (
        "80000.00",
        "profile",
        "60000.00",
    )
    # rent of 25,000 on 5 Dec takes the balance below 60,000
    assert body["firstLowBalanceDate"] == "2026-12-05"
    lowest = min(body["daily"], key=lambda d: (D(d["balance"]), d["date"]))
    assert (body["minimumBalance"], body["minimumBalanceDate"]) == (
        lowest["balance"],
        lowest["date"],
    )
    assert body["endingBalance"] == body["daily"][-1]["balance"]


def test_cashflow_default_threshold(env):
    client, _ = env
    body = client.get("/api/v1/forecast/cashflow?days=7").json()
    # average monthly expenses 52,000 -> 25% = 13,000 (above the Rs 5,000 floor)
    assert (body["thresholdSource"], body["lowBalanceThreshold"]) == ("default", "13000.00")


@pytest.mark.parametrize("days", ["6", "61"])
def test_cashflow_days_range(env, days):
    client, _ = env
    assert client.get(f"/api/v1/forecast/cashflow?days={days}").status_code == 422


# ---------- /health-score ----------


def test_health_score(env):
    client, state = env
    state["budgets"] = [
        SimpleNamespace(
            month=date(2026, 11, 1), category_id=CAT["groceries"], limit_amount=D("15000.00")
        )
    ]
    r = client.get("/api/v1/health-score")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["formulaVersion"] == "health-1.0" and body["factorsAvailable"] == 6
    factors = {f["id"]: f for f in body["factors"]}
    assert list(factors) == [
        "savings_rate",
        "emergency_fund",
        "emi_burden",
        "budget_adherence",
        "spending_stability",
        "investment_consistency",
    ]
    # Sep-Nov: income 3,00,000; expenses 3 x 52,000 -> 48% saved -> 100
    assert factors["savings_rate"]["value"] == 0.48 and factors["savings_rate"]["score"] == 100
    # cash 80,000 / essential 52,000 a month = 1.5 months of 6 -> 25
    assert (factors["emergency_fund"]["value"], factors["emergency_fund"]["score"]) == (1.5, 25)
    assert factors["emergency_fund"]["valueUnit"] == "months"
    assert factors["emi_burden"]["value"] == 0.15 and factors["emi_burden"]["score"] == 100
    assert factors["budget_adherence"]["score"] == 100
    assert factors["emergency_fund"]["recommendation"].startswith("Build cash to cover 6 months")
    assert body["recommendations"][0] == factors["emergency_fund"]["recommendation"]
    # (25x100 + 20x25 + 20x100 + 15x100 + 10x100 + 10x100) / 100 = 85
    assert (body["score"], body["band"]) == (85, "strong")
    assert sum(f["contribution"] for f in body["factors"]) == 85.0
    assert body["missingFactors"] == [] and body["disclaimer"]
    assert body["explanation"].startswith("85/100 (strong) from 6 of 6 factors")


def test_health_score_with_too_little_data(env):
    client, state = env
    state["data"] = finance(balance=None, records=[], tracked=[])
    body = client.get("/api/v1/health-score").json()
    assert (body["score"], body["band"], body["changeFromLastMonth"]) == (None, None, None)
    assert body["factorsAvailable"] == 0 and len(body["missingFactors"]) == 6
    assert body["explanation"].startswith("Not enough data for a score: 0 of 6 factors")
    assert all(f["recommendation"] for f in body["factors"])


def test_health_score_uses_the_emergency_goal_when_no_balance(env):
    client, state = env
    state["data"] = finance(balance=None)
    state["goals"] = [
        SimpleNamespace(
            goal_type=GoalType.EMERGENCY_FUND,
            status=GoalStatus.ACTIVE,
            current_amount=D("312000.00"),
        )
    ]
    factors = {f["id"]: f for f in client.get("/api/v1/health-score").json()["factors"]}
    assert factors["emergency_fund"]["value"] == 6.0 and factors["emergency_fund"]["score"] == 100


def test_health_change_from_last_month(env):
    client, _ = env
    body = client.get("/api/v1/health-score").json()
    assert body["changeFromLastMonth"] == 0  # same pattern every month


# ---------- auth, isolation, OpenAPI ----------

PATHS = ["/api/v1/forecast", "/api/v1/forecast/cashflow", "/api/v1/health-score"]


@pytest.mark.parametrize("path", PATHS)
def test_requires_authentication(client, path):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r = client.get(path)
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert (r.status_code, r.json()["error"]["code"]) == (401, "NOT_AUTHENTICATED")


@pytest.mark.parametrize("path", PATHS)
def test_unknown_query_parameter(env, path):
    client, _ = env
    r = client.get(f"{path}?userId={uuid.uuid4()}")
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNKNOWN_QUERY_PARAMETER"


def test_data_is_loaded_for_the_signed_in_user_only(env):
    client, state = env
    for path in PATHS:
        client.get(path)
    assert {call[0] for call in state["calls"]} == {USER}
    assert (USER, 7) in state["calls"]  # the health score loads 7 months


def test_openapi_documents_forecast_and_health(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in PATHS:
        op = paths[path]["get"]
        assert op.get("security") and "401" in op["responses"]
