from fastapi import APIRouter, status

from app.api.deps import CurrentUser, DbSession
from app.core.security import create_access_token
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse
from app.schemas.common import error_responses
from app.schemas.user import UserOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(409, 422, 503),
)
def register(body: RegisterRequest, db: DbSession) -> UserOut:
    """Create an account. Does not log in; call /auth/login afterwards."""
    return UserOut.model_validate(auth_service.register_user(db, body))


@router.post("/login", response_model=TokenResponse, responses=error_responses(401, 422, 503))
def login(body: LoginRequest, db: DbSession) -> TokenResponse:
    user = auth_service.authenticate(db, body.email, body.password)
    token, expires_in = create_access_token(user.id)
    return TokenResponse(access_token=token, expires_in=expires_in)


@router.get("/me", response_model=UserOut, responses=error_responses(401, 503))
def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
