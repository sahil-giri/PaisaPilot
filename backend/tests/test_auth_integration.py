"""Auth flow against a real PostgreSQL database (TEST_DATABASE_URL)."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import select

from app.core.security import create_access_token
from app.db.base import Base
from app.models.user import User

pytestmark = pytest.mark.integration

PASSWORD = "Sahi-Password-2026"


def _register(client, email="asha@example.in", password=PASSWORD, name="Asha Iyer"):
    return client.post(
        "/api/v1/auth/register", json={"email": email, "password": password, "full_name": name}
    )


def _login(client, email="asha@example.in", password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_migrations_match_models(migrated_engine):
    with migrated_engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def test_readyz_with_database(db_client):
    r = db_client.get("/readyz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "database": "ok"}


def test_register_creates_user_with_argon2_hash(db_client, db_session):
    r = _register(db_client, email="Asha@Example.IN")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == "asha@example.in"
    assert body["full_name"] == "Asha Iyer"
    assert "password" not in body and "password_hash" not in body

    stored = db_session.scalar(select(User).where(User.email == "asha@example.in"))
    assert stored is not None
    assert stored.password_hash.startswith("$argon2id$")
    assert PASSWORD not in stored.password_hash


def test_duplicate_email_is_409_case_insensitive(db_client):
    assert _register(db_client).status_code == 201
    r = _register(db_client, email="ASHA@example.in")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "EMAIL_ALREADY_REGISTERED"


def test_login_and_me(db_client):
    _register(db_client)
    r = _login(db_client, email="ASHA@EXAMPLE.IN")
    assert r.status_code == 200, r.text
    tok = r.json()
    assert tok["token_type"] == "bearer"
    assert tok["expires_in"] > 0

    me = db_client.get("/api/v1/auth/me", headers=_auth(tok["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "asha@example.in"


def test_wrong_password_and_unknown_email_look_identical(db_client):
    _register(db_client)
    wrong = _login(db_client, password="Wrong-Password-1")
    unknown = _login(db_client, email="nobody@example.in")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_me_rejects_garbage_token(db_client):
    r = db_client.get("/api/v1/auth/me", headers=_auth("not.a.jwt"))
    assert r.status_code == 401


def test_token_for_missing_user_rejected(db_client):
    import uuid

    token, _ = create_access_token(uuid.uuid4())
    assert db_client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_inactive_user_cannot_log_in_or_use_token(db_client, db_session):
    _register(db_client)
    token = _login(db_client).json()["access_token"]
    user = db_session.scalar(select(User).where(User.email == "asha@example.in"))
    user.is_active = False
    db_session.commit()
    assert _login(db_client).status_code == 401
    assert db_client.get("/api/v1/auth/me", headers=_auth(token)).status_code == 401


def test_each_token_sees_only_its_own_user(db_client):
    _register(db_client, email="asha@example.in", name="Asha Iyer")
    _register(db_client, email="rohan@example.in", name="Rohan Mehta")
    asha = _login(db_client, email="asha@example.in").json()["access_token"]
    rohan = _login(db_client, email="rohan@example.in").json()["access_token"]
    assert db_client.get("/api/v1/auth/me", headers=_auth(asha)).json()["full_name"] == "Asha Iyer"
    assert (
        db_client.get("/api/v1/auth/me", headers=_auth(rohan)).json()["full_name"] == "Rohan Mehta"
    )
