from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Column, ForeignKey, Numeric, String, Table
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


def user_fk(unique: bool = False) -> Mapped[int]:
    """Link to users. Deleting a user deletes their rows too."""
    return mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True, unique=unique
    )


class Budget(TimestampMixin, Base):
    __tablename__ = "budgets"
    __table_args__ = (
        CheckConstraint("payday_day BETWEEN 1 AND 31", name="payday_day_range"),
        CheckConstraint("savings >= 0", name="savings_positive"),
        CheckConstraint(
            "monthly_limit_mode IN ('off', 'fixed', 'percent')", name="monthly_limit_mode_valid"
        ),
        CheckConstraint(
            "monthly_limit_percent IS NULL OR "
            "(monthly_limit_percent > 0 AND monthly_limit_percent <= 100)",
            name="monthly_limit_percent_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(unique=True)  # one budget per user
    starting_balance: Mapped[Decimal] = mapped_column(server_default="0")
    # Deprecated (#115): no longer read or written; the payday deposit is rule 1.
    # Drop in a later migration.
    payday_amount: Mapped[Decimal | None]
    payday_day: Mapped[int | None]
    savings: Mapped[Decimal] = mapped_column(server_default="0")
    monthly_purchase_limit: Mapped[Decimal | None]
    # "off": no limit (amount and percentage kept). "fixed": monthly_purchase_limit as
    # typed. "percent": monthly_limit_percent % of the money available to spend
    # (rule 2, plus purchases already counted this month), recomputed when the wallet,
    # savings or instalments change.
    monthly_limit_mode: Mapped[str] = mapped_column(String(10), server_default="fixed")
    monthly_limit_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    max_instalment: Mapped[Decimal | None]
    payment_methods: Mapped[list[str]] = mapped_column(
        ARRAY(String(30)), server_default="{}"
    )

    user: Mapped[User] = relationship(back_populates="budget")


class Income(TimestampMixin, Base):
    __tablename__ = "incomes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    label: Mapped[str] = mapped_column(String(100))
    amount: Mapped[Decimal]
    is_variable: Mapped[bool] = mapped_column(server_default="false")
    monthly_history: Mapped[list[Decimal]] = mapped_column(
        ARRAY(Numeric(12, 3)), server_default="{}"
    )

    user: Mapped[User] = relationship(back_populates="incomes")


class FixedExpense(TimestampMixin, Base):
    __tablename__ = "fixed_expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    label: Mapped[str] = mapped_column(String(100))
    amount: Mapped[Decimal]

    user: Mapped[User] = relationship(back_populates="fixed_expenses")


class Instalment(TimestampMixin, Base):
    __tablename__ = "instalments"
    __table_args__ = (
        CheckConstraint("debit_day BETWEEN 1 AND 31", name="debit_day_range"),
        CheckConstraint("months_count > 0", name="months_count_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    label: Mapped[str] = mapped_column(String(100))
    monthly_amount: Mapped[Decimal]
    debit_day: Mapped[int]
    months_count: Mapped[int]
    start_date: Mapped[date]

    user: Mapped[User] = relationship(back_populates="instalments")

    def months_remaining(self, today: date) -> int:
        elapsed = (today.year - self.start_date.year) * 12 + (
            today.month - self.start_date.month
        )
        return max(self.months_count - elapsed, 0)


user_categories = Table(
    "user_categories",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column(
        "category_id", ForeignKey("categories.id", ondelete="CASCADE"), primary_key=True
    ),
)


# Shops the user buys from (step 4 of onboarding). The first scan reads these.
user_shops = Table(
    "user_shops",
    Base.metadata,
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
    Column("shop_id", ForeignKey("shops.id", ondelete="CASCADE"), primary_key=True),
)


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)


class WantedProduct(TimestampMixin, Base):
    __tablename__ = "wanted_products"
    __table_args__ = (
        CheckConstraint(
            "price_min IS NULL OR price_max IS NULL OR price_min <= price_max",
            name="price_range_valid",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    label: Mapped[str] = mapped_column(String(150))
    price_min: Mapped[Decimal | None]
    price_max: Mapped[Decimal | None]

    user: Mapped[User] = relationship(back_populates="wanted_products")


class PastPurchase(TimestampMixin, Base):
    __tablename__ = "past_purchases"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk()
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    label: Mapped[str] = mapped_column(String(150))
    amount: Mapped[Decimal | None]
    purchase_date: Mapped[date | None]

    user: Mapped[User] = relationship(back_populates="past_purchases")