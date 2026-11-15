import logging
import secrets
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.rate_limit import rate_limit
from app.core.security import (
    OAuthStateError,
    create_oauth_state,
    decode_oauth_state,
)
from app.services import auth as auth_service
from app.services import oauth as oauth_service
from app.services.oauth import GoogleClient, GoogleError, get_google_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/auth/oauth", tags=["auth"])

# Rate limit: 20/min per IP on both ends of the Google flow
_OAUTH_START_PER_IP = rate_limit("oauth-start", 20, 60)
_OAUTH_CALLBACK_PER_IP = rate_limit("oauth-callback", 20, 60)

NONCE_COOKIE = "oauth_nonce"
NONCE_COOKIE_PATH = "/api/v1/auth/oauth"
NONCE_MAX_AGE_SECONDS = 600


def _secure_cookie() -> bool:
    return settings.environment != "development"


def _failure_redirect() -> RedirectResponse:
    response = RedirectResponse(
        f"{settings.frontend_url}/login?error=google_failed", status_code=303
    )
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(NONCE_COOKIE, path=NONCE_COOKIE_PATH)
    return response


def _fail(reason: str) -> RedirectResponse:
    logger.warning("Google sign-in failed: %s", reason)
    return _failure_redirect()


@router.get("/google", dependencies=[Depends(_OAUTH_START_PER_IP)])
def google_start() -> RedirectResponse:
    """Send the browser to Google's consent screen."""
    if not oauth_service.is_configured():
        raise AppError(
            503, "OAUTH_NOT_CONFIGURED", "Google sign-in is not configured"
        )
    nonce = secrets.token_urlsafe(32)
    response = RedirectResponse(
        oauth_service.build_authorization_url(create_oauth_state(nonce)),
        status_code=302,
    )
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(
        NONCE_COOKIE,
        nonce,
        max_age=NONCE_MAX_AGE_SECONDS,
        path=NONCE_COOKIE_PATH,
        httponly=True,
        samesite="lax",
        secure=_secure_cookie(),
    )
    return response


@router.get("/google/callback", dependencies=[Depends(_OAUTH_CALLBACK_PER_IP)])
def google_callback(
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    oauth_nonce: str | None = Cookie(default=None),
    db: Session = Depends(get_db),
    google: GoogleClient = Depends(get_google_client),
) -> RedirectResponse:
    """Google sends the browser back here. Always ends in a redirect to the frontend."""
    if not oauth_service.is_configured():
        return _fail("not configured")
    if error:
        return _fail(f"google returned error={error[:50]!r}")
    if not code or not state:
        return _fail("missing code or state")
    try:
        state_nonce = decode_oauth_state(state)
    except OAuthStateError as exc:
        return _fail(str(exc))
    # Login-CSRF protection: the state must belong to this very browser
    if not oauth_nonce or not secrets.compare_digest(
        state_nonce.encode(), oauth_nonce.encode()
    ):
        return _fail("nonce cookie missing or different from state")

    try:
        access_token = google.exchange_code(code)
        profile = google.fetch_profile(access_token)
        user = oauth_service.sign_in_with_google(db, profile)
    except GoogleError as exc:
        return _fail(str(exc))
    except Exception:  # never show the browser a 500 in the middle of a redirect flow
        db.rollback()
        logger.exception("Google sign-in crashed")
        return _failure_redirect()

    tokens = auth_service.issue_tokens(user.id)
    # Tokens go in the URL fragment: it is never sent to a server or in Referer
    fragment = urlencode(
        {
            "access_token": tokens.access_token,
            "refresh_token": tokens.refresh_token,
            "token_type": tokens.token_type,
        }
    )
    response = RedirectResponse(
        f"{settings.frontend_url}/auth/callback#{fragment}", status_code=303
    )
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.delete_cookie(NONCE_COOKIE, path=NONCE_COOKIE_PATH)
    return response
