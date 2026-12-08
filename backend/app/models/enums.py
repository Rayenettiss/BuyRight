import enum

from sqlalchemy import Enum


class UserStatus(enum.StrEnum):
    STUDENT = "student"
    EMPLOYEE = "employee"
    FREELANCE = "freelance"
    OTHER = "other"


class UserRole(enum.StrEnum):
    USER = "user"
    ADMIN = "admin"


class ChunkType(enum.StrEnum):
    IDENTITY = "identity"
    SPECS = "specs"
    DESCRIPTION = "description"


class WalletOperationType(enum.StrEnum):
    TOP_UP = "top_up"
    EXPENSE = "expense"
    INSTALMENT = "instalment"


def text_enum(enum_cls: type[enum.Enum], name: str) -> Enum:
    """Stored as text with a check, instead of a native Postgres enum."""
    return Enum(
        enum_cls, name=name, native_enum=False, create_constraint=True, length=20
    )
