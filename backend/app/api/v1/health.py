from fastapi import APIRouter
from sqlalchemy import text

from app import __version__
from app.api.deps import DbSession
from app.core.errors import AppError
from app.schemas.common import error_responses

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness: the process is up. Does not touch the database."""
    return {"status": "ok", "version": __version__}


@router.get("/readyz", responses=error_responses(503))
def readyz(db: DbSession) -> dict[str, str]:
    """Readiness: the database is reachable (this also wakes a suspended Neon compute)."""
    try:
        db.execute(text("SELECT 1"))
    except Exception as exc:
        raise AppError(503, "DATABASE_UNAVAILABLE", "Database is unreachable") from exc
    return {"status": "ok", "database": "ok"}
