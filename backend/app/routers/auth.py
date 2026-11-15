from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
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


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    user = auth_service.register_user(db, body.email, body.password)
    tokens = auth_service.issue_tokens(user.id)
    return AuthResponse(user=UserRead.model_validate(user), **tokens.model_dump())


@router.post("/login")
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenPair:
    user = auth_service.authenticate_user(db, body.email, body.password)
    return auth_service.issue_tokens(user.id)


@router.post("/refresh")
def refresh(body: RefreshRequest, db: Session = Depends(get_db)) -> TokenPair:
    return auth_service.refresh_tokens(db, body.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(_: User = Depends(get_current_user)) -> Response:
    """Stateless: the client deletes its tokens. Needs a valid access token."""
    return Response(status_code=status.HTTP_204_NO_CONTENT)
