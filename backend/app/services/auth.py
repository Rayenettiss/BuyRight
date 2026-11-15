from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import TokenPair


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _email_taken() -> AppError:
    return AppError(
        409,
        "EMAIL_ALREADY_REGISTERED",
        "An account with this email already exists",
        field="email",
    )


def _invalid_credentials() -> AppError:
    # Same error for unknown email, wrong password and Google-only accounts
    return AppError(401, "INVALID_CREDENTIALS", "Invalid email or password")


def issue_tokens(user_id: int) -> TokenPair:
    return TokenPair(
        access_token=create_access_token(user_id),
        refresh_token=create_refresh_token(user_id),
    )


def register_user(db: Session, email: str, password: str) -> User:
    email = normalise_email(email)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise _email_taken()
    user = User(email=email, password_hash=hash_password(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # two sign-ups with the same email at once
        db.rollback()
        raise _email_taken() from None
    db.refresh(user)
    return user


def authenticate_user(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == normalise_email(email)))
    if user is None or user.password_hash is None:
        raise _invalid_credentials()
    if not verify_password(password, user.password_hash):
        raise _invalid_credentials()
    return user


def refresh_tokens(db: Session, refresh_token: str) -> TokenPair:
    user_id = decode_token(refresh_token, "refresh")
    if db.get(User, user_id) is None:
        raise AppError(401, "INVALID_TOKEN", "Invalid token")
    return issue_tokens(user_id)
