import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import settings
from app.core.errors import AppError

ALGORITHM = "HS256"
TokenType = Literal["access", "refresh"]

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """True only on a match. Never raises, even on a malformed stored hash."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def _create_token(user_id: int, token_type: TokenType, lifetime: timedelta) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def create_access_token(user_id: int) -> str:
    return _create_token(
        user_id, "access", timedelta(minutes=settings.access_token_minutes)
    )


def create_refresh_token(user_id: int) -> str:
    return _create_token(
        user_id, "refresh", timedelta(days=settings.refresh_token_days)
    )


def _unauthorized(message: str) -> AppError:
    return AppError(401, "INVALID_TOKEN", message)


def decode_token(token: str, expected_type: TokenType) -> int:
    """Return the user id in the token, or raise a 401 AppError."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "type", "iat", "exp"]},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("Token has expired") from None
    except jwt.InvalidTokenError:
        raise _unauthorized("Invalid token") from None
    if payload["type"] != expected_type:
        raise _unauthorized("Wrong token type")
    try:
        return int(payload["sub"])
    except (TypeError, ValueError):
        raise _unauthorized("Invalid token") from None


# --- Google OAuth state ------------------------------------------------------

OAUTH_STATE_MINUTES = 10


class OAuthStateError(Exception):
    """The OAuth `state` is missing, forged, expired or of the wrong type."""


def create_oauth_state(nonce: str) -> str:
    """Signed `state` for the Google redirect. The nonce also sits in a cookie."""
    now = datetime.now(UTC)
    payload = {
        "type": "oauth_state",
        "nonce": nonce,
        "iat": now,
        "exp": now + timedelta(minutes=OAUTH_STATE_MINUTES),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_oauth_state(state: str) -> str:
    """Return the nonce in the state, or raise OAuthStateError."""
    try:
        payload = jwt.decode(
            state,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["type", "nonce", "exp"]},
        )
    except jwt.InvalidTokenError:
        raise OAuthStateError("invalid or expired state") from None
    nonce = payload["nonce"]
    if payload["type"] != "oauth_state" or not isinstance(nonce, str) or not nonce:
        raise OAuthStateError("wrong state type")
    return nonce


# --- Password reset ----------------------------------------------------------


def _password_fingerprint(password_hash: str | None) -> str:
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:32]


def create_reset_token(user_id: int, password_hash: str | None) -> str:
    """Signed, expiring reset token that dies as soon as the password changes.

    The `pwd` claim fingerprints the current password hash, so using the link
    (which changes the hash) makes it single-use without storing anything.
    """
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "type": "reset",
        "pwd": _password_fingerprint(password_hash),
        "iat": now,
        "exp": now + timedelta(minutes=settings.reset_token_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def invalid_reset_token() -> AppError:
    return AppError(
        400, "INVALID_RESET_TOKEN", "This reset link is invalid or has expired"
    )


def decode_reset_token(token: str) -> tuple[int, str]:
    """Return (user id, pwd claim), or raise a 400 INVALID_RESET_TOKEN."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[ALGORITHM],
            options={"require": ["sub", "type", "pwd", "exp"]},
        )
        if payload["type"] != "reset":
            raise invalid_reset_token()
        return int(payload["sub"]), str(payload["pwd"])
    except (jwt.InvalidTokenError, TypeError, ValueError):
        raise invalid_reset_token() from None


def reset_token_matches_password(pwd_claim: str, password_hash: str | None) -> bool:
    """False once the password changed since the token was issued."""
    return hmac.compare_digest(pwd_claim, _password_fingerprint(password_hash))
