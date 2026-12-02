from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import select

from app.api import deps
from app.core.security import create_access_token
from app.db import session
from app.main import app
from app.models.enums import PaymentMode, TxnSource, TxnType
from app.models.transaction import Transaction
from app.schemas.simulations import WhatIfRequest
from app.services import forecast, simulations
from tests import test_forecast_health_api_unit as fixtures
from tests.ledger import txn

pytest_plugins = ("tests.test_financial_scope",)

USER = fixtures.USER
OTHER = UUID(int=42)
AS_OF = fixtures.AS_OF
STRESS = "/api/v1/stress-test"
TWIN = "/api/v1/simulations/what-if"
EXPENSE = {"kind": "emergency_expense", "amount": "1200.00", "date": "2026-12-04"}
REDUCTION = {"kind": "income_reduction", "percent": 25, "startDate": "2026-12-05"}
TWIN_BODY = {
    "months": 2,
    "adjustments": [
        {"kind": "extra_income", "amount": "5000.00", "date": "2027-01-15"},
        {"kind": "extra_expense", "amount": "1200.00", "date": "2027-02-15"},
    ],
}


def auth(user=USER, token=None):
    return {"Authorization": f"Bearer {token or create_access_token(user)[0]}"}


@pytest.fixture
def api(client, monkeypatch):
    state = SimpleNamespace(
        data=fixtures.finance(),
        owner=USER,
        events=[],
        real=True,
        loader_calls=[],
    )

    class ReadSession:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            state.events.append("close")

        def begin(self):
            state.events.append("begin")

        def execute(self, statement):
            assert str(statement) == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
            state.events.append("set transaction")

        def scalar(self, statement):
            assert state.owner in statement.compile().params.values()
            state.events.append("dataset")
            return state.real

        def rollback(self):
            state.events.append("rollback")

    def active_user(db, user_id):
        assert isinstance(db, ReadSession) and state.events[-1] == "set transaction"
        state.events.append("auth")
        state.owner = user_id
        return SimpleNamespace(id=user_id)

    def load(db, user_id, as_of):
        if db is not None:  # Legacy direct calls used for comparison have no DB.
            assert isinstance(db, ReadSession) and state.events[-1] == "dataset"
            assert user_id == state.owner and as_of == AS_OF
            state.events.append("financial reads")
            state.loader_calls.append(user_id)
        return state.data if user_id == USER else fixtures.finance(tracked=[])

    monkeypatch.setattr(session, "get_engine", object)
    monkeypatch.setattr(session, "_session_factory", lambda _: ReadSession)
    monkeypatch.setattr(deps, "get_active_user", active_user)
    monkeypatch.setattr(forecast, "load_finance", load)
    monkeypatch.setattr(simulations, "today_ist", lambda: AS_OF)
    assert deps.get_calculation_context not in app.dependency_overrides
    return client, state


def test_comparison_baseline_parity_and_scenario_independence(api):
    client, state = api
    recurring = {
        "kind": "recurring_expense_increase",
        "startDate": "2026-12-05",
        "recurringPaymentId": str(fixtures.RENT.id),
        "increaseAmount": "1500.00",
    }
    loss = {"kind": "income_loss", "startDate": "2026-12-05"}
    scenarios = [EXPENSE, REDUCTION, recurring, EXPENSE, loss]
    r = client.post(f"{STRESS}/compare", headers=auth(), json={"days": 35, "scenarios": scenarios})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    assert state.events == [
        "begin",
        "set transaction",
        "auth",
        "dataset",
        "financial reads",
        "rollback",
        "close",
    ]
    assert state.loader_calls == [USER]
    result = r.json()
    assert result["baseline"] == forecast.cashflow(None, USER, 35, AS_OF).model_dump(mode="json")
    assert result["results"][0] == result["results"][3]
    assert result["results"][0]["delta"]["endingBalance"] == "-1200.00"
    assert result["results"][2]["delta"]["endingBalance"] == "-3000.00"
    assert result["results"][2]["scenario"]["startDate"] == "2026-12-05"
    assert result["results"][4]["delta"]["endingBalance"] == "-100000.00"
    reverse = client.post(
        f"{STRESS}/compare", headers=auth(), json={"days": 35, "scenarios": scenarios[::-1]}
    ).json()
    assert reverse["baseline"] == result["baseline"]
    assert reverse["results"] == result["results"][::-1]
    for scenario, expected in zip(scenarios, result["results"], strict=True):
        single = client.post(STRESS, headers=auth(), json={"days": 35, "scenario": scenario}).json()
        assert single["baseline"] == result["baseline"]
        assert {key: single[key] for key in expected} == expected
    assert state.data.tracked == [fixtures.SALARY, fixtures.RENT]


def test_twin_uses_recorded_actuals_and_keeps_running_cash_deltas(api):
    client, state = api
    state.data.records.append(txn(AS_OF, "50.00", "Real income", TxnType.INCOME))
    result = client.post(TWIN, headers=auth(), json=TWIN_BODY)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["basis"]["actualMonthToDate"]["income"] == "50.00"
    old = forecast.forecast(None, USER, 2, AS_OF).model_dump(mode="json")
    first, second = body["months"]
    for item, legacy in zip(body["months"], old["forecasts"], strict=True):
        assert item["baseline"] == {key: legacy[key] for key in item["baseline"]}
    assert first["delta"]["income"] == first["delta"]["projectedClosingBalance"] == "5000.00"
    assert second["delta"]["expenses"] == "1200.00"
    assert second["delta"]["projectedClosingBalance"] == "3800.00"
    assert second["delta"]["income"] == "0.00"


def test_demo_only_data_is_never_loaded_and_missing_balance_is_explicit(api):
    client, state = api
    state.real = False
    stress = client.post(STRESS, headers=auth(), json={"days": 7, "scenario": EXPENSE})
    assert stress.status_code == 422 and stress.json()["error"]["code"] == "BALANCE_REQUIRED"
    result = client.post(TWIN, headers=auth(), json=TWIN_BODY).json()
    assert state.loader_calls == []
    month = result["months"][0]
    assert month["baseline"]["income"] == "0.00"
    assert month["projected"]["income"] == "5000.00"
    assert all(
        month[key]["projectedClosingBalance"] is None for key in ("baseline", "projected", "delta")
    )


def test_stale_snapshot_is_flagged_without_claiming_actual_bank_cash(api):
    client, state = api
    state.data.accounts[0] = replace(state.data.accounts[0], balance_as_of=date(2026, 1, 1))
    result = client.post(TWIN, headers=auth(), json=TWIN_BODY).json()
    assert result["basis"]["balanceLedgerStart"] == "2026-06-01"
    assert result["basis"]["hasSnapshotsBeforeLedger"] is True
    assert result["basis"]["balance"]["accounts"][0]["isStale"] is True
    assert "predate the loaded ledger" in result["disclaimer"]


def test_foreign_and_ineligible_recurring_targets_are_indistinguishable(api):
    client, _ = api

    def request(user, target):
        return client.post(
            STRESS,
            headers=auth(user),
            json={
                "days": 7,
                "scenario": {
                    "kind": "recurring_expense_increase",
                    "startDate": "2026-12-03",
                    "recurringPaymentId": str(target),
                    "increaseAmount": "25.00",
                },
            },
        )

    responses = [
        request(OTHER, fixtures.RENT.id),
        request(USER, fixtures.SALARY.id),
        request(USER, UUID(int=999)),
    ]
    assert all(r.status_code == 404 for r in responses)
    assert all(r.json() == responses[0].json() for r in responses)


def test_simulation_authentication_and_strict_payloads(api):
    client, state = api
    body = {"days": 7, "scenario": EXPENSE}
    expired = create_access_token(USER, now=datetime.now(UTC) - timedelta(days=10))[0]
    for headers in ({}, auth(token="invalid"), auth(token=expired)):
        assert client.post(STRESS, headers=headers, json=body).status_code == 401
    assert state.loader_calls == []
    for bad in (
        {**body, "userId": str(OTHER)},
        {"days": 7, "scenarios": [EXPENSE, EXPENSE]},
        {"days": 6, "scenario": EXPENSE},
        {**body, "scenario": {**EXPENSE, "amount": "1e999999"}},
        {**body, "scenario": {**EXPENSE, "date": "2026-12-02"}},
    ):
        assert client.post(STRESS, headers=auth(), json=bad).status_code == 422
    assert client.post(f"{STRESS}?userId={OTHER}", headers=auth(), json=body).status_code == 422
    for scenarios in ([EXPENSE], [EXPENSE] * 6):
        assert (
            client.post(
                f"{STRESS}/compare", headers=auth(), json={"days": 7, "scenarios": scenarios}
            ).status_code
            == 422
        )
    assert (
        client.post(
            TWIN,
            headers=auth(),
            json={
                "months": 1,
                "adjustments": [{"kind": "extra_income", "amount": "1.00", "date": "2026-12-31"}],
            },
        ).status_code
        == 422
    )


def test_calculated_amount_overflow_is_reported_as_validation(api):
    client, _ = api
    response = client.post(
        STRESS,
        headers=auth(),
        json={"days": 7, "scenario": {**EXPENSE, "amount": "999999999999.99"}},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SIMULATION_AMOUNT_OUT_OF_RANGE"


def _increase(payment):
    return {
        "kind": "recurring_expense_increase",
        "recurringPaymentId": str(payment.id),
        "increaseAmount": "125.00",
        "startDate": "2026-12-03",
    }


@pytest.mark.parametrize("updates", [{"is_active": False}, {"end_date": AS_OF}])
def test_inactive_or_ended_recurring_expense_is_unavailable(api, updates):
    client, state = api
    payment = replace(fixtures.RENT, **updates)
    state.data.tracked = [payment]
    response = client.post(STRESS, headers=auth(), json={"days": 7, "scenario": _increase(payment)})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "RECURRING_NOT_FOUND"


def test_active_recurring_expense_without_a_due_date_in_horizon_has_zero_delta(api):
    client, state = api
    payment = replace(fixtures.RENT, day_of_month=20)
    state.data.tracked = [payment]
    response = client.post(STRESS, headers=auth(), json={"days": 7, "scenario": _increase(payment)})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["projected"] == body["baseline"]
    assert body["delta"] == {"endingBalance": "0.00", "minimumBalance": "0.00"}


def test_comparison_accepts_five_scenarios_at_the_sixty_day_limit(api):
    client, state = api
    end = (AS_OF + timedelta(days=60)).isoformat()
    scenarios = [{**EXPENSE, "date": end, "amount": f"{i}.00"} for i in range(1, 6)]
    response = client.post(
        f"{STRESS}/compare", headers=auth(), json={"days": 60, "scenarios": scenarios}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["baseline"]["daily"]) == 60
    assert body["baseline"]["daily"][-1]["date"] == end
    assert [result["scenario"] for result in body["results"]] == scenarios
    assert [result["delta"]["endingBalance"] for result in body["results"]] == [
        f"-{i}.00" for i in range(1, 6)
    ]
    assert state.loader_calls == [USER]
    assert (
        client.post(
            f"{STRESS}/compare", headers=auth(), json={"days": 61, "scenarios": scenarios}
        ).status_code
        == 422
    )


def test_three_month_twin_combines_same_day_changes_and_keeps_partial_balance_visible(api):
    client, state = api
    state.data.accounts.append(
        replace(
            state.data.accounts[0],
            id=UUID(int=887),
            name="No opening balance",
            current_balance=None,
            balance_as_of=None,
        )
    )
    response = client.post(
        TWIN,
        headers=auth(),
        json={
            "months": 3,
            "adjustments": [
                {"kind": "extra_income", "amount": "70.00", "date": "2027-01-01"},
                {"kind": "extra_income", "amount": "30.00", "date": "2027-01-01"},
                {"kind": "extra_expense", "amount": "25.00", "date": "2027-01-01"},
                {"kind": "extra_expense", "amount": "50.00", "date": "2027-03-31"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    balance = body["basis"]["balance"]
    assert balance["startingBalance"] == "80000.00"
    assert balance["accountsWithoutBalance"] == ["No opening balance"]
    assert [month["month"] for month in body["months"]] == ["2027-01", "2027-02", "2027-03"]
    jan, feb, mar = (month["delta"] for month in body["months"])
    assert (jan["income"], jan["expenses"], jan["projectedClosingBalance"]) == (
        "100.00",
        "25.00",
        "75.00",
    )
    assert (feb["income"], feb["expenses"], feb["projectedClosingBalance"]) == (
        "0.00",
        "0.00",
        "75.00",
    )
    assert (mar["expenses"], mar["projectedClosingBalance"]) == ("50.00", "25.00")


def test_openapi_declares_bearer_auth_and_distinct_simulation_request_shapes(client):
    spec = client.get("/openapi.json").json()
    components = spec["components"]
    scheme = components["securitySchemes"]["HTTPBearer"]
    assert (scheme["type"], scheme["scheme"]) == ("http", "bearer")
    for path, required in (
        (STRESS, {"days", "scenario"}),
        (f"{STRESS}/compare", {"days", "scenarios"}),
        (TWIN, {"months", "adjustments"}),
    ):
        operation = spec["paths"][path]["post"]
        assert operation["security"] == [{"HTTPBearer": []}]
        request = operation["requestBody"]
        assert request["required"] is True
        ref = request["content"]["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
        schema = components["schemas"][ref]
        assert set(schema["required"]) == set(schema["properties"]) == required
        assert schema["additionalProperties"] is False
    assert set(
        components["schemas"]["StressRequest"]["properties"]["scenario"]["discriminator"]["mapping"]
    ) == {
        "emergency_expense",
        "income_reduction",
        "income_loss",
        "recurring_expense_increase",
    }


def test_simulations_read_imported_real_rows_only_and_leave_the_ledger_unchanged(
    ledger, monkeypatch
):
    monkeypatch.setattr(simulations, "today_ist", lambda: AS_OF)
    for owner, source, amount in (
        (USER, TxnSource.IMPORT, "80.00"),
        (USER, TxnSource.DEMO, "900.00"),
        (OTHER, TxnSource.IMPORT, "999.00"),
    ):
        ledger.add(
            Transaction(
                user_id=owner,
                source=source,
                txn_type=TxnType.INCOME,
                amount=Decimal(amount),
                txn_date=AS_OF,
                description="Fixture",
                payment_mode=PaymentMode.OTHER,
            )
        )
    ledger.flush()
    statement = select(Transaction.id, Transaction.user_id, Transaction.source, Transaction.amount)
    before = set(ledger.execute(statement))
    result = simulations.what_if(ledger, USER, WhatIfRequest.model_validate(TWIN_BODY))
    assert result.basis.actual_month_to_date.income == Decimal("80.00")
    assert set(ledger.execute(statement)) == before
    assert not ledger.new and not ledger.dirty and not ledger.deleted


# SHA-256 of complete, compact wire JSON captured before changing the forecast engine.
@pytest.mark.parametrize(
    ("case", "monthly", "daily"),
    [
        (
            "regular",
            "9d94e278cacd3524c8028c0f775ea7ff1cfee3a884e74ac5a29bb2c360cb2eb9",
            "eee62314a1b248688cfa1201217e0fef6b9007d2fa1fd29d8671b1b7dbc2666b",
        ),
        (
            "stale",
            "7826dbcb9cdb89fdfe983e869d07e0c92a28387c155c9b85ee64365d9c4a540d",
            "c47d33c1eb12582fa47195c5e0d67693b76dd4a59e7ae247e9d5f71eca0bddcf",
        ),
        ("empty", "b2c3fb43da54a867607ad9becbc88ec526c9c519b872494fe6280ccd68ee3bae", None),
    ],
)
def test_legacy_forecast_and_cashflow_full_response_parity(monkeypatch, case, monthly, daily):
    monkeypatch.setattr(fixtures, "SAVINGS", UUID(int=17))
    data = fixtures.finance()
    if case == "stale":
        data = fixtures.finance(balance="400.00", threshold="700.00")
        data.accounts[0] = replace(data.accounts[0], balance_as_of=date(2026, 8, 1))
    elif case == "empty":
        data = fixtures.finance(balance=None, records=[], tracked=[])
    monkeypatch.setattr(forecast, "load_finance", lambda *_: data)
    assert (
        sha256(forecast.forecast(None, USER, 3, AS_OF).model_dump_json().encode()).hexdigest()
        == monthly
    )
    if daily:
        assert (
            sha256(forecast.cashflow(None, USER, 30, AS_OF).model_dump_json().encode()).hexdigest()
            == daily
        )
