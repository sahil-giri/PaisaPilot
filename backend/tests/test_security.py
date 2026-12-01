from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest

from app.core.config import get_settings
from app.core.security import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_is_argon2id_and_salted():
    h1 = hash_password("Correct-Horse-9")
    h2 = hash_password("Correct-Horse-9")
    assert h1.startswith("$argon2id$")
    assert h1 != h2
    assert "Correct-Horse-9" not in h1


def test_verify_password():
    h = hash_password("Correct-Horse-9")
    assert verify_password(h, "Correct-Horse-9")
    assert not verify_password(h, "correct-horse-9")
    assert not verify_password("not-a-hash", "Correct-Horse-9")


def test_token_round_trip():
    user_id = uuid4()
    token, expires_in = create_access_token(user_id)
    assert expires_in == get_settings().access_token_expire_minutes * 60
    assert decode_access_token(token) == user_id


def test_expired_token_rejected():
    token, _ = create_access_token(uuid4(), now=datetime.now(UTC) - timedelta(days=2))
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)


def test_token_signed_with_other_key_rejected():
    forged = jwt.encode(
        {"sub": str(uuid4()), "type": "access", "iat": 0, "exp": 9_999_999_999},
        "some-other-secret-key-that-is-long-enough-123",
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_unsigned_token_rejected():
    forged = jwt.encode(
        {"sub": str(uuid4()), "type": "access", "iat": 0, "exp": 9_999_999_999},
        key=None,
        algorithm="none",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(forged)


def test_wrong_token_type_rejected():
    settings = get_settings()
    token = jwt.encode(
        {"sub": str(uuid4()), "type": "refresh", "iat": 0, "exp": 9_999_999_999},
        settings.jwt_secret_key,
        algorithm="HS256",
    )
    with pytest.raises(InvalidTokenError):
        decode_access_token(token)
