from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator

from app.models.enums import UserRole


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    role: UserRole
    setup_completed: bool
    full_name: str | None = None
    status: str | None = None
    # True when the account has a password (False: Google-only). The hash itself is
    # never exposed; the client uses this to ask for the right confirmation.
    has_password: bool = True

    @model_validator(mode="before")
    @classmethod
    def _fill_has_password(cls, data: Any) -> Any:
        if hasattr(data, "password_hash"):
            return {
                "id": data.id,
                "email": data.email,
                "role": data.role,
                "setup_completed": data.setup_completed,
                "full_name": data.full_name,
                "status": data.status,
                "has_password": data.password_hash is not None,
            }
        return data


class AuthResponse(TokenPair):
    user: UserRead


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class MessageResponse(BaseModel):
    message: str


class ResetPasswordRequest(BaseModel):
    token: str = Field(max_length=2048)
    password: str = Field(min_length=8, max_length=128)


class DeleteAccountRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Password accounts send their password; Google-only accounts type DELETE.
    password: str | None = Field(default=None, max_length=128)
    confirmation: str | None = Field(default=None, max_length=50)
