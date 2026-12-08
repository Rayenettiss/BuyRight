"""Wallet transactions: top-ups, expenses, and instalment purchases."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin
from app.models.enums import WalletOperationType, text_enum

if TYPE_CHECKING:
    from app.models.profile import Instalment
    from app.models.user import User


class WalletTransaction(TimestampMixin, Base):
    __tablename__ = "wallet_transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("length(trim(label)) > 0", name="label_nonempty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[WalletOperationType] = mapped_column(
        text_enum(WalletOperationType, "wallet_operation_type")
    )
    label: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    counts_toward_limit: Mapped[bool] = mapped_column(
        server_default="false", default=False
    )
    instalment_id: Mapped[int | None] = mapped_column(
        ForeignKey("instalments.id", ondelete="SET NULL"), index=True
    )
    occurred_on: Mapped[date]

    user: Mapped[User] = relationship(back_populates="wallet_transactions")
    instalment: Mapped[Instalment | None] = relationship()


class PaydayDeposit(TimestampMixin, Base):
    """Record of a monthly payday deposit (at most one per user per month).

    ``payday_amount`` is the gross income; ``net_amount`` is what reached the wallet
    (income minus fixed expenses and instalments, never below 0). ``savings_deducted``
    is kept for old rows and is always 0 now.
    """

    __tablename__ = "payday_deposits"
    __table_args__ = (
        UniqueConstraint("user_id", "year", "month", name="uq_payday_deposits_user_month"),
        CheckConstraint("month BETWEEN 1 AND 12", name="payday_month_range"),
        CheckConstraint("payday_amount > 0", name="payday_amount_positive"),
        CheckConstraint("savings_deducted >= 0", name="savings_deducted_nonnegative"),
        CheckConstraint("instalments_deducted >= 0", name="instalments_deducted_nonnegative"),
        CheckConstraint(
            "fixed_expenses_deducted >= 0", name="fixed_expenses_deducted_nonnegative"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    year: Mapped[int]
    month: Mapped[int]
    payday_amount: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    savings_deducted: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    instalments_deducted: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    fixed_expenses_deducted: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), server_default="0"
    )
    net_amount: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    occurred_on: Mapped[date]
    wallet_transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("wallet_transactions.id", ondelete="SET NULL"), index=True
    )

    user: Mapped[User] = relationship(back_populates="payday_deposits")
    wallet_transaction: Mapped[WalletTransaction | None] = relationship()
