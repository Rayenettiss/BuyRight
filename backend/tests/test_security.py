from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import settings
from app.core.errors import AppError
from app.core.security import (
    ALGORITHM,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def _token(**overrides) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": "7",
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    payload.update(overrides)
    payload = {k: v for k, v in payload.items() if v is not None}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def test_hash_is_argon2_and_not_plain():
    hashed = hash_password("s3cret-pass")
    assert hashed != "s3cret-pass"
    assert hashed.startswith("$argon2")


def test_hash_is_salted():
    assert hash_password("same-password") != hash_password("same-password")


@pytest.mark.parametrize(
    ("password", "stored", "expected"),
    [
        ("s3cret-pass", hash_password("s3cret-pass"), True),
        ("wrong-pass", hash_password("s3cret-pass"), False),
        ("", hash_password("s3cret-pass"), False),
        ("s3cret-pass", "not-a-valid-hash", False),
        ("s3cret-pass", "", False),
    ],
)
def test_verify_password(password, stored, expected):
    assert verify_password(password, stored) is expected


@pytest.mark.parametrize(
    ("create", "token_type"),
    [(create_access_token, "access"), (create_refresh_token, "refresh")],
)
def test_token_round_trip_and_claims(create, token_type):
    token = create(42)
    assert decode_token(token, token_type) == 42
    claims = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
    assert claims["sub"] == "42"
    assert claims["type"] == token_type
    assert {"iat", "exp"} <= claims.keys()


def test_refresh_lives_longer_than_access():
    access = jwt.decode(
        create_access_token(1), settings.jwt_secret, algorithms=[ALGORITHM]
    )
    refresh = jwt.decode(
        create_refresh_token(1), settings.jwt_secret, algorithms=[ALGORITHM]
    )
    assert refresh["exp"] > access["exp"]


@pytest.mark.parametrize(
    ("token", "expected_type", "message"),
    [
        (_token(exp=datetime.now(UTC) - timedelta(seconds=10)), "access", "expired"),
        (_token(), "refresh", "Wrong token type"),
        (_token(type="refresh"), "access", "Wrong token type"),
        (_token(type="bogus"), "access", "Wrong token type"),
        ("not.a.jwt", "access", "Invalid token"),
        ("", "access", "Invalid token"),
        (_token() + "x", "access", "Invalid token"),
        (_token(sub=None), "access", "Invalid token"),
        (_token(sub="abc"), "access", "Invalid token"),
        (
            jwt.encode(
                {"sub": "7", "type": "access", "iat": 0, "exp": 9999999999},
                "another-secret-key-that-is-long-enough",
                algorithm=ALGORITHM,
            ),
            "access",
            "Invalid token",
        ),
    ],
)
def test_decode_token_rejects(token, expected_type, message):
    with pytest.raises(AppError) as exc:
        decode_token(token, expected_type)
    assert exc.value.status_code == 401
    assert exc.value.code == "INVALID_TOKEN"
    assert message.lower() in exc.value.message.lower()


def test_decode_rejects_alg_none():
    forged = jwt.encode(
        {"sub": "7", "type": "access", "iat": 0, "exp": 9999999999},
        key=None,
        algorithm="none",
    )
    with pytest.raises(AppError):
        decode_token(forged, "access")
