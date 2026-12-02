"""M4 forecasting and M5 health score on real PostgreSQL (Neon TEST branch only).

Same non-migrating fixtures as tests/test_m1_integration.py: the TEST database must already
be at the code's head revision; every test runs in a rolled-back transaction (nothing is
committed). Not run until database testing is approved.
"""

import pytest

from app.core.config import Settings
from app.services import demo as demo_svc
from app.services import forecast as forecast_svc
from app.services import health as health_svc
from tests.factories import make_user
from tests.test_m1_integration import AS_OF, api, m1_engine, session  # noqa: F401

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def pinned_today(monkeypatch):
    monkeypatch.setattr(forecast_svc, "today_ist", lambda: AS_OF)
    monkeypatch.setattr(health_svc, "today_ist", lambda: AS_OF)
    monkeypatch.setattr(
        demo_svc,
        "get_settings",
        lambda: Settings(_env_file=None, environment="development", jwt_secret_key="x" * 40),
    )


def demo_user(api, session, email):  # noqa: F811
    user, auth = make_user(session, email)
    demo_svc.load_demo_data(session, user.id, AS_OF)
    return user, auth


def test_forecast_on_demo_data(api, session):  # noqa: F811
    _, auth = demo_user(api, session, "m4.forecast@example.in")
    r = api.get("/api/v1/forecast", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["historyMonths"] == ["2026-09", "2026-10", "2026-11"]
    assert [f["month"] for f in body["forecasts"]] == ["2027-01", "2027-02", "2027-03"]
    jan = body["forecasts"][0]
    assert jan["recurring"]["income"] == "120000.00"  # the demo salary, tracked
    assert jan["projectedClosingBalance"] is None  # demo accounts have no balances
    assert body["confidence"]["level"] == "high"
    assert body["accuracy"]["monthsEvaluated"] == 3
    assert body["balance"]["accountsWithoutBalance"] == ["Salary Account"]


def test_cashflow_needs_a_balance_then_projects(api, session):  # noqa: F811
    _, auth = demo_user(api, session, "m4.cashflow@example.in")
    r = api.get("/api/v1/forecast/cashflow", headers=auth)
    assert r.status_code == 422 and r.json()["error"]["code"] == "BALANCE_REQUIRED"
    accounts = api.get("/api/v1/accounts", headers=auth).json()["items"]
    savings = next(a for a in accounts if a["accountType"] == "savings")
    patch = {"currentBalance": "84250.00", "balanceAsOf": "2026-11-30"}
    assert (
        api.patch(f"/api/v1/accounts/{savings['id']}", json=patch, headers=auth).status_code == 200
    )
    body = api.get("/api/v1/forecast/cashflow?days=30", headers=auth).json()
    assert len(body["daily"]) == 30 and body["daily"][0]["date"] == "2026-12-03"
    assert body["balance"]["accounts"][0]["enteredBalance"] == "84250.00"
    assert body["thresholdSource"] == "default"
    forecast = api.get("/api/v1/forecast?months=1", headers=auth).json()
    assert forecast["forecasts"][0]["projectedClosingBalance"] is not None


def test_health_score_on_demo_data(api, session):  # noqa: F811
    _, auth = demo_user(api, session, "m5.health@example.in")
    body = api.get("/api/v1/health-score", headers=auth).json()
    factors = {f["id"]: f for f in body["factors"]}
    assert len(factors) == 6 and body["formulaVersion"] == "health-1.0"
    assert "emergency-fund goal" in factors["emergency_fund"]["note"]  # no balances: goal used
    assert body["score"] is not None and body["band"] in {"strong", "steady", "fragile", "critical"}
    assert factors["emi_burden"]["note"].endswith("so it can't judge your total debt.")


def test_isolation_and_empty_user(api, session):  # noqa: F811
    demo_user(api, session, "m4.owner@example.in")
    _, other = make_user(session, "m4.other@example.in")
    forecast = api.get("/api/v1/forecast", headers=other).json()
    assert forecast["historyMonths"] == [] and forecast["confidence"]["level"] == "low"
    assert forecast["forecasts"][0]["income"] == "0.00"
    health = api.get("/api/v1/health-score", headers=other).json()
    assert health["score"] is None and health["factorsAvailable"] == 0
    r = api.get("/api/v1/forecast/cashflow", headers=other)
    assert r.json()["error"]["code"] == "BALANCE_REQUIRED"
