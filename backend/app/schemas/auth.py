from typing import Annotated, Literal

from pydantic import AfterValidator, EmailStr, Field, StringConstraints

from app.schemas.common import ApiModel, ApiRequest


def _lower(value: str) -> str:
    return value.lower()


NormalizedEmail = Annotated[EmailStr, AfterValidator(_lower)]
# Argon2 handles long inputs fine; the upper bound only limits abuse.
Password = Annotated[str, Field(min_length=8, max_length=128)]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RegisterRequest(ApiRequest):
    email: NormalizedEmail
    password: Password
    full_name: FullName


class LoginRequest(ApiRequest):
    email: NormalizedEmail
    password: Annotated[str, Field(min_length=1, max_length=128)]


class TokenResponse(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105  (OAuth token type, not a secret)
    expires_in: int = Field(description="Seconds until the token expires")
