from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.rate_limit import allow, rate_limit
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    DeleteAccountRequest,
    ForgotPasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    TokenPair,
    UserRead,
)
from app.services import account as account_service
from app.services import auth as auth_service
from app.services import email as email_service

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
# Forgot password: 5 per 15 min per IP (429), 3 per 15 min per email (silent)
_FORGOT_WINDOW = 15 * 60
_FORGOT_PER_IP = rate_limit("forgot-ip", 5, _FORGOT_WINDOW)
_FORGOT_PER_EMAIL_LIMIT = 3
# Reset password: 10 per 15 min per IP stops guessing of tokens
_RESET_PER_IP = rate_limit("reset-ip", 10, _FORGOT_WINDOW)
# Delete account: 5/min per IP (the password is checked, so this also limits guessing)
_DELETE_ACCOUNT_PER_IP = rate_limit("delete-account", 5, 60)

FORGOT_PASSWORD_MESSAGE = (
    "If an account exists for this email, a reset link has been sent."
)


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


@router.get("/me", response_model=UserRead)
def me(user: User = Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(user)


@router.post(
    "/delete-account",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(_DELETE_ACCOUNT_PER_IP)],
)
def delete_account(
    body: DeleteAccountRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Deletes the account and everything it owns. POST, not DELETE: it has a body."""
    account_service.delete_account(db, user, body)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(_FORGOT_PER_IP)],
)
def forgot_password(
    body: ForgotPasswordRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Always the same answer, so nobody can find out which emails have an account."""
    email = auth_service.normalise_email(body.email)
    if allow(f"forgot-email:{email}", _FORGOT_PER_EMAIL_LIMIT, _FORGOT_WINDOW):
        user = db.scalar(select(User).where(User.email == email))
        if user is not None:
            # Sent after the response, so response time does not reveal the account
            background.add_task(
                email_service.send_password_reset_email,
                user.email,
                auth_service.build_reset_link(user),
            )
    return MessageResponse(message=FORGOT_PASSWORD_MESSAGE)


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(_RESET_PER_IP)],
)
def reset_password(
    body: ResetPasswordRequest, db: Session = Depends(get_db)
) -> Response:
    auth_service.reset_password(db, body.token, body.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
