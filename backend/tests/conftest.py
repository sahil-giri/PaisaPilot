"""Test setup.

Unit tests need nothing. Integration tests (marked `integration`) need TEST_DATABASE_URL, taken
from the environment or backend/.env. That database is WIPED (alembic downgrade base) and
re-migrated at the start of the run, so point it at a dedicated Neon branch, never real data.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from dotenv import dotenv_values

BACKEND_DIR = Path(__file__).resolve().parents[1]
_dotenv = dotenv_values(BACKEND_DIR / ".env")

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL") or _dotenv.get("TEST_DATABASE_URL") or ""
_protected_urls = {
    u
    for u in (
        os.environ.get("DATABASE_URL"),
        os.environ.get("DATABASE_URL_DIRECT"),
        _dotenv.get("DATABASE_URL"),
        _dotenv.get("DATABASE_URL_DIRECT"),
    )
    if u
}

# Environment variables override backend/.env, so the app under test can only ever see the
# test database (or none at all).
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-" + "x" * 48
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["DATABASE_URL_DIRECT"] = ""

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.session import build_engine, get_db, normalize_database_url  # noqa: E402
from app.main import app  # noqa: E402


def database_identity(url: str) -> tuple[str, int, str]:
    """(host, port, database) with every spelling of the same server collapsed together.

    Hostnames are case-insensitive and may carry a trailing dot; Neon's pooled hostname is
    the direct one with "-pooler" appended to the endpoint ID; the default port is 5432.
    """
    u = normalize_database_url(url)
    host = (u.host or "").lower().rstrip(".")
    first, dot, rest = host.partition(".")
    if first.endswith("-pooler"):
        host = first.removesuffix("-pooler") + dot + rest
    return host, u.port or 5432, u.database or ""


def same_database(a: str, b: str) -> bool:
    """True if a and b may be the same database. Fails closed: unparseable means 'same'."""
    try:
        return database_identity(a) == database_identity(b)
    except Exception:
        return True


if TEST_DATABASE_URL and any(same_database(TEST_DATABASE_URL, u) for u in _protected_urls):
    pytest.exit(
        "TEST_DATABASE_URL may point at the same database as DATABASE_URL or "
        "DATABASE_URL_DIRECT (or could not be parsed); refusing to run any tests"
    )


def alembic_config(url: str) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.attributes["database_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Client for tests that don't need a database."""
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL not set; skipping database integration tests")
    cfg = alembic_config(TEST_DATABASE_URL)
    command.downgrade(cfg, "base")  # also proves every downgrade works
    command.upgrade(cfg, "head")
    engine = build_engine(TEST_DATABASE_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(migrated_engine: Engine) -> Iterator[Session]:
    """Session inside an outer transaction that is rolled back after each test.

    Application code may call commit(); with create_savepoint those commits only release a
    SAVEPOINT, so nothing persists between tests.
    """
    connection = migrated_engine.connect()
    outer = connection.begin()
    session = Session(
        bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False
    )
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def db_client(db_session: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.dependency_overrides.pop(get_db, None)
