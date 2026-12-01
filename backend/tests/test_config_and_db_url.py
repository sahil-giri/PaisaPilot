import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.db.session import build_engine, is_pooled_neon_url, normalize_database_url

NEON_POOLED = "postgresql://u:p@ep-cool-sun-123-pooler.ap-southeast-1.aws.neon.tech/paisapilot"
NEON_DIRECT = "postgresql://u:p@ep-cool-sun-123.ap-southeast-1.aws.neon.tech/paisapilot"


def test_neon_url_gets_psycopg_driver_and_ssl():
    url = normalize_database_url(NEON_POOLED)
    assert url.drivername == "postgresql+psycopg"
    assert url.query["sslmode"] == "require"


def test_existing_sslmode_is_kept():
    url = normalize_database_url(NEON_DIRECT + "?sslmode=verify-full")
    assert url.query["sslmode"] == "verify-full"


def test_postgres_scheme_alias():
    assert normalize_database_url("postgres://u:p@localhost/db").drivername == "postgresql+psycopg"


def test_local_url_has_no_forced_ssl():
    assert "sslmode" not in normalize_database_url("postgresql://u:p@localhost/db").query


def test_pooler_detection():
    assert is_pooled_neon_url(normalize_database_url(NEON_POOLED))
    assert not is_pooled_neon_url(normalize_database_url(NEON_DIRECT))


def test_engine_builds_without_connecting():
    engine = build_engine(NEON_POOLED)
    assert engine.url.drivername == "postgresql+psycopg"
    engine.dispose()


def test_production_requires_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret_key="")


def test_short_jwt_secret_rejected():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, jwt_secret_key="short")


def test_dev_gets_ephemeral_secret_and_blank_db_is_none():
    s = Settings(_env_file=None, environment="development", jwt_secret_key="", database_url="")
    assert len(s.jwt_secret_key) >= 32
    assert s.database_url is None


def test_cors_origins_parsed():
    s = Settings(_env_file=None, cors_origins="http://a.test, http://b.test,")
    assert s.cors_origin_list == ["http://a.test", "http://b.test"]


def test_migration_url_prefers_direct():
    s = Settings(_env_file=None, database_url=NEON_POOLED, database_url_direct=NEON_DIRECT)
    assert s.migration_database_url == NEON_DIRECT
