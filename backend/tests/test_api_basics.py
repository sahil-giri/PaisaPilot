"""API behaviour that does not need a database."""

from app.db import session as session_module
from app.db.session import get_db
from app.main import app


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_readyz_without_database_returns_503(client, monkeypatch):
    monkeypatch.setattr(session_module, "get_engine", lambda: None)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "DATABASE_NOT_CONFIGURED"


def test_unknown_route_uses_error_envelope(client):
    r = client.get("/api/v1/nope")
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "NOT_FOUND", "message": "Not Found", "details": None}}


def test_me_without_token_is_401(client, monkeypatch):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r = client.get("/api/v1/auth/me")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "NOT_AUTHENTICATED"
    assert r.headers["www-authenticate"] == "Bearer"


def test_validation_error_envelope(client):
    app.dependency_overrides[get_db] = lambda: None
    try:
        r = client.post(
            "/api/v1/auth/register",
            json={"email": "not-an-email", "password": "short", "full_name": ""},
        )
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "VALIDATION_ERROR"
    fields = {d["field"] for d in body["details"]}
    assert {"body.email", "body.password", "body.full_name"} <= fields


def test_cors_allows_frontend_dev_origin(client):
    r = client.options(
        "/api/v1/auth/me",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_openapi_documents_bearer_auth_and_error_model(client):
    spec = client.get("/openapi.json").json()
    assert "HTTPBearer" in spec["components"]["securitySchemes"]
    assert "ErrorResponse" in spec["components"]["schemas"]
