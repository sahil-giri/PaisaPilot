from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import InvalidTokenError, decode_access_token
from app.db.session import get_calculation_db, get_db
from app.models.user import User
from app.services.auth_service import get_active_user

_bearer = HTTPBearer(auto_error=False, description="Paste the access_token from /auth/login")

DbSession = Annotated[Session, Depends(get_db)]


def _unauthorized(message: str) -> AppError:
    return AppError(401, "NOT_AUTHENTICATED", message, headers={"WWW-Authenticate": "Bearer"})


def get_current_user(
    db: DbSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise _unauthorized("Missing bearer token")
    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidTokenError:
        raise _unauthorized("Invalid or expired token") from None
    user = get_active_user(db, user_id)
    if user is None:
        raise _unauthorized("Invalid or expired token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True)
class CalculationContext:
    db: Session
    user_id: UUID


def get_calculation_context(
    db: Annotated[Session, Depends(get_calculation_db)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> CalculationContext:
    return CalculationContext(db, get_current_user(db, credentials).id)


CurrentCalculation = Annotated[CalculationContext, Depends(get_calculation_context)]


def _query_aliases(dependant) -> set[str]:
    names = {p.alias for p in dependant.query_params}
    for sub in dependant.dependencies:
        names |= _query_aliases(sub)
    return names


def reject_unknown_query_params(request: Request) -> None:
    """Return 422 for query parameters the endpoint doesn't declare.

    FastAPI ignores unknown query parameters by default, so a typo or an old snake_case name
    (`?date_from=` instead of `?dateFrom=`) would silently return data for the wrong period.
    """
    route = request.scope.get("route")
    if route is None or not hasattr(route, "dependant"):
        return
    allowed = _query_aliases(route.dependant)
    unknown = sorted(set(request.query_params.keys()) - allowed)
    if unknown:
        raise AppError(
            422,
            "UNKNOWN_QUERY_PARAMETER",
            f"Unknown query parameter(s): {', '.join(unknown)}",
            {"unknown": unknown, "allowed": sorted(allowed)},
        )
