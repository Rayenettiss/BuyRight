from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, String
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin
from app.models.enums import UserRole, UserStatus, text_enum

if TYPE_CHECKING:
    from app.models.profile import (
        Budget,
        Category,
        FixedExpense,
        Income,
        Instalment,
        PastPurchase,
        WantedProduct,
    )
    from app.models.wallet import PaydayDeposit, WalletTransaction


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
    # Onboarding wizard: when the user left its last screen, and which sections
    # they skipped (see app/services/onboarding.py).
    onboarding_finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    onboarding_skipped: Mapped[list[str]] = mapped_column(
        ARRAY(String(20)), server_default="{}", default=list
    )

    # In-app notification switches (M7-03), all on by default.
    notify_price_drop: Mapped[bool] = mapped_column(server_default="true", default=True)
    notify_back_in_stock: Mapped[bool] = mapped_column(server_default="true", default=True)
    notify_payday: Mapped[bool] = mapped_column(server_default="true", default=True)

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
    wallet_transactions: Mapped[list[WalletTransaction]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    payday_deposits: Mapped[list[PaydayDeposit]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
