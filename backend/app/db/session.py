"""Engine/session setup, tuned for Neon serverless PostgreSQL."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import AppError


def normalize_database_url(raw_url: str) -> URL:
    """Accept Neon's postgresql:// string and select the psycopg (v3) driver.

    Also enforces sslmode=require for Neon hosts if the string omits it.
    """
    url = make_url(raw_url)
    if url.drivername in ("postgres", "postgresql"):
        url = url.set(drivername="postgresql+psycopg")
    if url.host and url.host.endswith(".neon.tech") and "sslmode" not in url.query:
        url = url.update_query_dict({"sslmode": "require"})
    return url


def is_pooled_neon_url(url: URL) -> bool:
    return bool(url.host) and "-pooler." in url.host


def build_engine(raw_url: str) -> Engine:
    url = normalize_database_url(raw_url)
    connect_args: dict[str, object] = {}
    if is_pooled_neon_url(url):
        # Neon's PgBouncer runs in transaction mode; avoid server-side prepared statements.
        connect_args["prepare_threshold"] = None
    return create_engine(
        url,
        pool_pre_ping=True,  # Neon computes auto-suspend; detect dead connections
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
        connect_args=connect_args,
    )


@lru_cache
def get_engine() -> Engine | None:
    url = get_settings().database_url
    return build_engine(url) if url else None


@lru_cache
def _session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a session. Rolls back on error; callers commit explicitly."""
    engine = get_engine()
    if engine is None:
        raise AppError(503, "DATABASE_NOT_CONFIGURED", "Database is not configured")
    session = _session_factory(engine)()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
