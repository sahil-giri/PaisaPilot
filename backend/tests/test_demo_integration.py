"""Demo data loading against real PostgreSQL (TEST_DATABASE_URL)."""

from datetime import date

import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.core.time import today_ist
from app.demo.generator import generate_demo_dataset
from app.engines.analytics import TxnRecord, compute_totals
from app.models.account import Account
from app.models.enums import TxnSource
from app.models.transaction import Transaction
from app.services import demo as demo_svc
from tests.factories import make_txn, make_user

pytestmark = pytest.mark.integration

URL = "/api/v1/dev/demo-data"
CONFIRM = {"reset": True, "confirm": demo_svc.RESET_CONFIRMATION}


@pytest.fixture(autouse=True)
def development(monkeypatch):
    monkeypatch.setattr(
        demo_svc,
        "get_settings",
        lambda: Settings(_env_file=None, environment="development", jwt_secret_key="x" * 40),
    )


def _count(db, model, user):
    return db.scalar(select(func.count()).select_from(model).where(model.user_id == user.id))


def test_load_into_empty_account(db_client, db_session):
    user, auth = make_user(db_session, "demo@paisapilot.local")
    r = db_client.post(URL, json={}, headers=auth)
    assert r.status_code == 201, r.text
    body = r.json()
    expected = generate_demo_dataset(today_ist())
    assert body["transactions"] == len(expected.transactions)
    assert body["reset"] is False
    assert _count(db_session, Transaction, user) == len(expected.transactions)
    assert _count(db_session, Account, user) == 2


def test_second_load_needs_reset_and_reset_does_not_duplicate(db_client, db_session):
    user, auth = make_user(db_session, "demo@paisapilot.local")
    first = db_client.post(URL, json={}, headers=auth).json()
    again = db_client.post(URL, json={}, headers=auth)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "DEMO_DATA_EXISTS"

    r = db_client.post(URL, json=CONFIRM, headers=auth)
    assert r.status_code == 201, r.text
    assert r.json()["reset"] is True
    assert _count(db_session, Transaction, user) == first["transactions"]
    assert _count(db_session, Account, user) == 2


def test_refuses_when_user_has_real_data_and_changes_nothing(db_client, db_session):
    user, auth = make_user(db_session, "real@example.in")
    real = make_txn(db_session, user, amount="499.00")
    for payload in ({}, CONFIRM):
        r = db_client.post(URL, json=payload, headers=auth)
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "USER_HAS_REAL_DATA"
    assert _count(db_session, Transaction, user) == 1
    assert db_session.get(Transaction, real.id).source == TxnSource.MANUAL


def test_only_the_callers_account_is_affected(db_client, db_session):
    _, a_auth = make_user(db_session, "a@example.in")
    b, b_auth = make_user(db_session, "b@example.in")
    db_client.post(URL, json={}, headers=b_auth)
    b_count = _count(db_session, Transaction, b)

    db_client.post(URL, json={}, headers=a_auth)
    db_client.post(URL, json=CONFIRM, headers=a_auth)  # A resets their own demo data
    assert _count(db_session, Transaction, b) == b_count  # B untouched


def test_analytics_on_demo_data_match_engine(db_client, db_session):
    _, auth = make_user(db_session, "demo@paisapilot.local")
    db_client.post(URL, json={}, headers=auth)
    data = generate_demo_dataset(today_ist())
    start, end = data.start_date, today_ist()
    expected = compute_totals(
        [TxnRecord(t.txn_date, t.txn_type, t.amount) for t in data.transactions]
    )
    s = db_client.get(
        f"/api/v1/analytics/summary?dateFrom={start}&dateTo={end}", headers=auth
    ).json()
    assert s["totalIncome"] == f"{expected.income:.2f}"
    assert s["totalExpenses"] == f"{expected.expenses:.2f}"
    assert s["totalTransfers"] == f"{expected.transfers:.2f}"


def test_cli_loads_for_existing_user(db_session, monkeypatch):
    """The CLI opens its own session, so it is exercised via the service it wraps."""
    user, _ = make_user(db_session, "cli@example.in")
    result = demo_svc.load_demo_data(db_session, user.id, date(2026, 12, 2))
    assert result.transactions > 100
