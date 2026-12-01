from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import (
    burn_password_check,
    hash_password,
    password_needs_rehash,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import RegisterRequest


def _invalid_credentials() -> AppError:
    # Same error for unknown email and wrong password, so emails can't be probed via login.
    return AppError(401, "INVALID_CREDENTIALS", "Incorrect email or password")


def register_user(db: Session, data: RegisterRequest) -> User:
    if db.scalar(select(User.id).where(User.email == data.email)) is not None:
        raise AppError(409, "EMAIL_ALREADY_REGISTERED", "An account with this email already exists")
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # concurrent registration with the same email
        db.rollback()
        raise AppError(
            409, "EMAIL_ALREADY_REGISTERED", "An account with this email already exists"
        ) from None
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        burn_password_check(password)
        raise _invalid_credentials()
    if not verify_password(user.password_hash, password) or not user.is_active:
        raise _invalid_credentials()
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
        db.commit()
    return user


def get_active_user(db: Session, user_id: UUID) -> User | None:
    user = db.get(User, user_id)
    return user if user is not None and user.is_active else None
