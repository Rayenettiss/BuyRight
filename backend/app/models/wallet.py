"""Wallet transactions: top-ups, expenses, and instalment purchases."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, String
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
