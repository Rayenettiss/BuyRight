import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user import User
from app.services.auth import normalise_email

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
HTTP_TIMEOUT_SECONDS = 10


class GoogleError(Exception):
    """Any failure talking to Google or a profile we refuse to trust.

    The message is for server logs only: it never holds a token, code or secret.
    """


@dataclass(frozen=True)
class GoogleProfile:
    sub: str
    email: str
    email_verified: bool
    name: str | None = None


def build_authorization_url(state: str) -> str:
    query = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "prompt": "select_account",
        }
    )
    return f"{GOOGLE_AUTH_URL}?{query}"


class GoogleClient:
    """Thin wrapper over Google's token and userinfo endpoints (tests replace it)."""

    def __init__(self, transport: httpx.BaseTransport | None = None) -> None:
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=HTTP_TIMEOUT_SECONDS, transport=self._transport)

    def exchange_code(self, code: str) -> str:
        """Trade the authorization code for an access token."""
        try:
            with self._client() as client:
                response = client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "grant_type": "authorization_code",
                        "client_id": settings.google_client_id,
                        "client_secret": settings.google_client_secret,
                        "redirect_uri": settings.google_redirect_uri,
                        "code": code,
                    },
                )
        except httpx.HTTPError as exc:
            raise GoogleError(f"token request failed: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise GoogleError(f"token endpoint answered {response.status_code}")
        try:
            body = response.json()
        except ValueError:
            body = None
        token = body.get("access_token") if isinstance(body, dict) else None
        if not isinstance(token, str) or not token:
            raise GoogleError("token endpoint returned no access token")
        return token

    def fetch_profile(self, access_token: str) -> GoogleProfile:
        try:
            with self._client() as client:
                response = client.get(
                    GOOGLE_USERINFO_URL,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
        except httpx.HTTPError as exc:
            raise GoogleError(f"userinfo request failed: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise GoogleError(f"userinfo endpoint answered {response.status_code}")
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise GoogleError("userinfo returned an unreadable body")
        sub, email, name = data.get("sub"), data.get("email"), data.get("name")
        if not isinstance(sub, str) or not sub:
            raise GoogleError("userinfo has no sub")
        if not isinstance(email, str) or not email.strip():
            raise GoogleError("userinfo has no email")
        return GoogleProfile(
            sub=sub,
            email=email,
            # Only a literal true counts ("false" strings and nulls do not)
            email_verified=data.get("email_verified") is True,
            name=name if isinstance(name, str) and name.strip() else None,
        )


def get_google_client() -> GoogleClient:
    """FastAPI dependency, overridden in tests."""
    return GoogleClient()


def is_configured() -> bool:
    return bool(settings.google_client_id and settings.google_client_secret)


def _find(db: Session, profile: GoogleProfile, email: str) -> User | None:
    user = db.scalar(select(User).where(User.google_id == profile.sub))
    if user is None:
        user = db.scalar(select(User).where(User.email == email))
    return user


def sign_in_with_google(db: Session, profile: GoogleProfile) -> User:
    """Find, link or create the user for a Google profile. Raises GoogleError."""
    if not profile.email_verified:
        raise GoogleError("google email is not verified")
    email = normalise_email(profile.email)
    if not email:
        raise GoogleError("google email is empty")

    user = _find(db, profile, email)
    if user is None:
        user = User(
            email=email,
            google_id=profile.sub,
            full_name=profile.name[:120] if profile.name else None,
            password_hash=None,
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError:  # same person signing in twice at once
            db.rollback()
            user = _find(db, profile, email)
            if user is None:
                raise GoogleError("could not create the user") from None
        else:
            db.refresh(user)
            return user

    if user.google_id is None:
        # Google verified this email, so the existing account is the same person
        user.google_id = profile.sub
        try:
            db.commit()
        except IntegrityError:  # this Google id got linked to someone else meanwhile
            db.rollback()
            raise GoogleError("could not link the google account") from None
        db.refresh(user)
    elif user.google_id != profile.sub:
        raise GoogleError("email belongs to an account linked to another google id")
    return user
