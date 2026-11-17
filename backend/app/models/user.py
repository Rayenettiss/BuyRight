from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin
from app.models.enums import UserRole, UserStatus, text_enum

if TYPE_CHECKING:
    from app.models.onboarding import OnboardingProgress
    from app.models.profile import (
        Budget,
        Category,
        FixedExpense,
        Income,
        Instalment,
        OnboardingProgress,
        PastPurchase,
        WantedProduct,
    )


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "password_hash IS NOT NULL OR google_id IS NOT NULL",
            name="has_login_method",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    # Account
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    google_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    language: Mapped[str] = mapped_column(String(5), server_default="fr")
    role: Mapped[UserRole] = mapped_column(
        text_enum(UserRole, "user_role"), server_default=UserRole.USER.name
    )

    # Profile (filled after sign-up, so it can be empty at first)
    full_name: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[UserStatus | None] = mapped_column(
        text_enum(UserStatus, "user_status")
    )
    photo_url: Mapped[str | None] = mapped_column(String(500))
    setup_completed: Mapped[bool] = mapped_column(server_default="false")

    # Links to the other tables
    budget: Mapped[Budget | None] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    incomes: Mapped[list[Income]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    fixed_expenses: Mapped[list[FixedExpense]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    instalments: Mapped[list[Instalment]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    wanted_products: Mapped[list[WantedProduct]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    past_purchases: Mapped[list[PastPurchase]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    categories: Mapped[list[Category]] = relationship(secondary="user_categories")
    onboarding_progress: Mapped[list[OnboardingProgress]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
