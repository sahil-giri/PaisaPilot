"""Engine/session setup, tuned for Neon serverless PostgreSQL."""

from collections.abc import Iterator
from functools import lru_cache

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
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


@lru_cache
def _reporting_engine(engine: Engine) -> Engine:
    return engine.execution_options(isolation_level="REPEATABLE READ")


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency yielding a session. Rolls back on error; callers commit explicitly."""
    engine = get_engine()
    if engine is None:
        raise AppError(503, "DATABASE_NOT_CONFIGURED", "Database is not configured")
    # Reports read several tables. Keep one snapshot if a concurrent request adds real data.
    bind = _reporting_engine(engine) if request.method == "GET" else engine
    session = _session_factory(bind)()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_calculation_db() -> Iterator[Session]:
    """One read-only snapshot for calculation POSTs, including their user lookup."""
    engine = get_engine()
    if engine is None:
        raise AppError(503, "DATABASE_NOT_CONFIGURED", "Database is not configured")
    with _session_factory(engine)() as session:
        session.begin()
        try:
            session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
            yield session
        finally:
            session.rollback()
