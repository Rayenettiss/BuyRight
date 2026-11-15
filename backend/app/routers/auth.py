from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import rate_limit
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserRead,
)
from app.services import auth as auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

# Rate limits (in-memory, per process). Window is in seconds.
# Sign-ups: 5/min per IP stops mass account creation
_REGISTER_PER_IP = rate_limit("register", 5, 60)
# Logins: 10/min per IP stops password spraying across many emails
_LOGIN_PER_IP = rate_limit("login-ip", 10, 60)
# Logins: 5/min per IP+email stops brute force on one account
_LOGIN_PER_IP_EMAIL = rate_limit("login-ip-email", 5, 60, key="ip+email")
# Token refresh: 30/min per IP (apps refresh often, but not in a loop)
_REFRESH_PER_IP = rate_limit("refresh", 30, 60)


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_REGISTER_PER_IP)],
)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    user = auth_service.register_user(db, body.email, body.password)
    tokens = auth_service.issue_tokens(user.id)
    return AuthResponse(user=UserRead.model_validate(user), **tokens.model_dump())


@router.post(
    "/login", dependencies=[Depends(_LOGIN_PER_IP), Depends(_LOGIN_PER_IP_EMAIL)]
)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenPair:
    user = auth_service.authenticate_user(db, body.email, body.password)
    return auth_service.issue_tokens(user.id)


@router.post("/refresh", dependencies=[Depends(_REFRESH_PER_IP)])
def refresh(body: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    return auth_service.refresh_tokens(db, body.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(_: User = Depends(get_current_user)) -> Response:
    """Stateless: the client deletes its tokens. Needs a valid access token."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)
