"""Exercise registration, login and private routes without an external database."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.security import create_access_token
from app.db.session import get_db
from app.engines.analytics import TxnRecord
from app.main import app
from app.models.enums import TxnType
from app.models.user import User
from app.services import dashboard

PREFIX = "/api/v1"
DAY = date(2026, 11, 20)
PASSWORD = "sample-test-password"


@pytest.fixture
def auth_client(client):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    User.__table__.create(engine)

    def session():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = session
    try:
        yield client
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def register_and_login(client, name):
    credentials = {"email": f"{name.lower()}@example.com", "password": PASSWORD}
    registered = client.post(f"{PREFIX}/auth/register", json={**credentials, "fullName": name})
    assert registered.status_code == 201
    assert "passwordHash" not in registered.json()
    login = client.post(f"{PREFIX}/auth/login", json=credentials)
    assert login.status_code == 200
    assert login.json()["tokenType"] == "bearer"
    assert login.json()["expiresIn"] > 0
    return registered.json()["id"], {"Authorization": f"Bearer {login.json()['accessToken']}"}


def test_real_tokens_select_the_correct_dashboard(auth_client, monkeypatch):
    asha_id, asha_token = register_and_login(auth_client, "Asha")
    rohan_id, rohan_token = register_and_login(auth_client, "Rohan")
    totals = {asha_id: Decimal("1000.25"), rohan_id: Decimal("20.00")}

    def records(db, user_id, start, end):
        assert start <= DAY <= end
        return [TxnRecord(DAY, TxnType.INCOME, totals[str(user_id)], None)]

    monkeypatch.setattr(dashboard, "fetch_records", records)
    monkeypatch.setattr(dashboard, "category_lookup", lambda db, user_id: {})
    monkeypatch.setattr(dashboard, "today_ist", lambda: DAY)
    monkeypatch.setattr(dashboard, "phase2_parts", lambda *args: dashboard.UNAVAILABLE)

    for user_id, auth in ((asha_id, asha_token), (rohan_id, rohan_token)):
        me = auth_client.get(f"{PREFIX}/auth/me", headers=auth)
        assert me.json()["id"] == user_id
        overview = auth_client.get(f"{PREFIX}/dashboard/overview", headers=auth)
        assert overview.status_code == 200
        assert overview.json()["thisMonth"]["income"] == str(totals[user_id])

    spoofed = auth_client.get(
        f"{PREFIX}/dashboard/overview", headers=asha_token, params={"user_id": rohan_id}
    )
    assert spoofed.status_code == 422


def test_private_routes_reject_missing_invalid_and_expired_sessions(auth_client):
    from uuid import uuid4

    expired, _ = create_access_token(uuid4(), now=datetime.now(UTC) - timedelta(days=30))
    for path in ("/auth/me", "/dashboard/overview", "/accounts", "/profile"):
        for headers in (
            {},
            {"Authorization": "Bearer invalid"},
            {"Authorization": f"Bearer {expired}"},
        ):
            assert auth_client.get(f"{PREFIX}{path}", headers=headers).status_code == 401

    bad_login = auth_client.post(
        f"{PREFIX}/auth/login", json={"email": "missing@example.com", "password": PASSWORD}
    )
    assert bad_login.status_code == 401
