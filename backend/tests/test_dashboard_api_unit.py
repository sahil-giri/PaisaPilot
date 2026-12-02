"""GET /api/v1/dashboard/overview: HTTP, schema and error behaviour. No database.

Data access is replaced with in-memory fixtures (see tests/test_dashboard_engine.py), so these
tests prove the endpoint wiring, serialisation and contract shape without touching PostgreSQL.
"""

import uuid
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.api.deps import get_current_user
from app.db import session as session_module
from app.db.session import get_db
from app.engines.analytics import TxnRecord
from app.engines.dashboard import build_dashboard
from app.main import app
from app.models.enums import TxnType
from app.schemas.dashboard import DashboardMonthSummary, DashboardOverview
from app.services import dashboard as dashboard_service
from tests.test_dashboard_engine import AS_OF, EXPECTED_EXAMPLE, FIXTURE_A, FIXTURE_B, LOOKUP

URL = "/api/v1/dashboard/overview"
USER_ID = uuid.UUID("eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")

TOP_LEVEL_KEYS = {
    "asOf", "currency", "availability", "healthScore", "thisMonth", "netSurplusThisMonth",
    "cashflow", "spendingByCategory", "upcomingBills", "upcomingBillsTotal", "leaks",
    "leaksMonthlyTotal", "algorithmVersion",
}  # fmt: skip


class _FakeUser:
    id = USER_ID


@pytest.fixture
def serve(client, monkeypatch):
    """Authenticated client whose data layer returns the given records (no database)."""
    calls: dict[str, tuple] = {}

    def _serve(records):
        def fake_fetch(db, user_id, start, end):
            calls["fetch"] = (user_id, start, end)
            return [r for r in records if start <= r.txn_date <= end]

        def fake_lookup(db, user_id):
            calls["lookup"] = (user_id,)
            return LOOKUP

        monkeypatch.setattr(dashboard_service, "fetch_records", fake_fetch)
        monkeypatch.setattr(dashboard_service, "category_lookup", fake_lookup)
        monkeypatch.setattr(dashboard_service, "today_ist", lambda: AS_OF)
        monkeypatch.setattr(
            dashboard_service, "phase2_parts", lambda db, user_id, as_of, records: parts["value"]
        )
        return calls

    parts = {"value": dashboard_service.UNAVAILABLE}

    app.dependency_overrides[get_current_user] = lambda: _FakeUser()
    app.dependency_overrides[get_db] = lambda: None
    yield client, _serve
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_db, None)


# ---------- the contract example, end to end --------------------------------------------


def test_http_response_equals_contract_example(serve):
    client, set_records = serve
    set_records(FIXTURE_A)
    r = client.get(URL)
    assert r.status_code == 200, r.text
    assert r.json() == EXPECTED_EXAMPLE


def test_pure_mapping_equals_contract_example():
    response = dashboard_service.overview_response(build_dashboard(FIXTURE_A, AS_OF, LOOKUP))
    assert response.model_dump(mode="json") == EXPECTED_EXAMPLE


def test_fetch_is_scoped_to_current_user_and_six_month_window(serve):
    client, set_records = serve
    calls = set_records(FIXTURE_A)
    client.get(URL)
    assert calls["fetch"] == (USER_ID, date(2026, 6, 1), date(2026, 11, 20))
    assert calls["lookup"] == (USER_ID,)


def test_fixture_b_over_http(serve):
    client, set_records = serve
    set_records(FIXTURE_B)
    body = client.get(URL).json()
    assert body["thisMonth"] == {
        "month": "2026-11",
        "income": "120000.00",
        "expenses": "65517.40",
        "investments": "20000.00",  # SIP + stocks; the ₹12,000 transfer is not here
        "savingsRate": 0.454,
    }
    assert body["netSurplusThisMonth"] == "54482.60"  # investments not subtracted
    assert body["cashflow"] == EXPECTED_EXAMPLE["cashflow"]
    assert body["spendingByCategory"] == EXPECTED_EXAMPLE["spendingByCategory"]


# ---------- v1 constants and empty states -----------------------------------------------


def test_v1_unavailable_sections(serve):
    client, set_records = serve
    set_records(FIXTURE_A)
    body = client.get(URL).json()
    assert set(body) == TOP_LEVEL_KEYS
    assert body["availability"] == EXPECTED_EXAMPLE["availability"]
    assert body["healthScore"] is None
    assert body["upcomingBills"] == [] and body["upcomingBillsTotal"] is None
    assert body["leaks"] == [] and body["leaksMonthlyTotal"] is None
    assert body["currency"] == "INR"
    assert body["algorithmVersion"] == "dashboard-1.1"


def test_brand_new_user_empty_state(serve):
    client, set_records = serve
    set_records([])
    body = client.get(URL).json()
    assert body["thisMonth"] == {
        "month": "2026-11",
        "income": "0.00",
        "expenses": "0.00",
        "investments": "0.00",
        "savingsRate": None,
    }
    assert body["netSurplusThisMonth"] == "0.00"
    assert [p["month"] for p in body["cashflow"]] == [
        "2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11",
    ]  # fmt: skip
    assert all(p["income"] == p["expenses"] == "0.00" for p in body["cashflow"])
    assert body["spendingByCategory"] == []


def test_negative_surplus_serialises_with_two_places(serve):
    client, set_records = serve
    set_records(
        [
            TxnRecord(date(2026, 11, 1), TxnType.INCOME, Decimal("50000")),
            TxnRecord(date(2026, 11, 2), TxnType.EXPENSE, Decimal("65000.5")),
        ]
    )
    body = client.get(URL).json()
    assert body["netSurplusThisMonth"] == "-15000.50"
    assert body["thisMonth"]["savingsRate"] == -0.3
    assert body["thisMonth"]["expenses"] == "65000.50"


# ---------- auth, query parameters, errors ---------------------------------------------


def test_requires_auth(client):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r = client.get(URL)
        bad = client.get(URL, headers={"Authorization": "Bearer not.a.jwt"})
    finally:
        app.dependency_overrides.pop(get_db, None)
    for resp in (r, bad):
        assert resp.status_code == 401
        assert resp.json()["error"]["code"] == "NOT_AUTHENTICATED"
        assert resp.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("query", ["month=2026-11", "asOf=2026-11-20", "months=6"])
def test_rejects_any_query_parameter(client, query):
    r = client.get(f"{URL}?{query}")
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "UNKNOWN_QUERY_PARAMETER"
    assert err["details"]["allowed"] == []


def test_database_not_configured_is_503(client, monkeypatch):
    monkeypatch.setattr(session_module, "get_engine", lambda: None)
    r = client.get(URL)
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "DATABASE_NOT_CONFIGURED"


# ---------- schema / OpenAPI -----------------------------------------------------------


def test_openapi_documents_the_endpoint(client):
    spec = client.get("/openapi.json").json()
    ops = spec["paths"][URL]
    assert set(ops) == {"get"}
    assert ops["get"]["security"]
    assert ops["get"].get("parameters", []) == []
    schemas = spec["components"]["schemas"]
    overview = schemas["DashboardOverview"]
    assert set(overview["properties"]) == TOP_LEVEL_KEYS
    month = schemas["DashboardMonthSummary"]["properties"]
    assert set(month) == {"month", "income", "expenses", "investments", "savingsRate"}
    assert month["investments"]["pattern"] == r"^\d{1,12}\.\d{2}$"  # never negative
    assert overview["properties"]["netSurplusThisMonth"]["pattern"].startswith("^-?")
    for nullable in ("healthScore", "upcomingBillsTotal", "leaksMonthlyTotal"):
        assert {"type": "null"} in overview["properties"][nullable]["anyOf"]
    change = schemas["DashboardCategorySpend"]["properties"]["changeVsLastMonth"]
    assert {"type": "null"} in change["anyOf"]


def test_non_negative_money_rejects_negative_investments():
    with pytest.raises(ValidationError):
        DashboardMonthSummary(
            month="2026-11", income="0", expenses="0", investments="-1.00", savings_rate=None
        )


def test_response_model_rejects_float_money():
    with pytest.raises(ValidationError):
        DashboardMonthSummary(
            month="2026-11", income=1.5, expenses="0", investments="0", savings_rate=None
        )


def test_dashboard_overview_model_is_camel_case_on_the_wire():
    body = dashboard_service.overview_response(build_dashboard([], AS_OF, LOOKUP))
    assert isinstance(body, DashboardOverview)
    assert set(body.model_dump(mode="json")) == TOP_LEVEL_KEYS
