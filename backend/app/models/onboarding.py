from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.user import User


class OnboardingProgress(TimestampMixin, Base):
    __tablename__ = "onboarding_progress"
    __table_args__ = (
        UniqueConstraint("user_id", "step_key", name="uq_onboarding_progress_user_step"),
        CheckConstraint(
            "step_key IN ('profile', 'income', 'budget', 'preferences', 'expenses', 'instalments')",
            name="step_key_valid",
        ),
        CheckConstraint(
            "(is_confirmed AND confirmed_at IS NOT NULL AND source_signature IS NOT NULL) "
            "OR (NOT is_confirmed AND confirmed_at IS NULL AND source_signature IS NULL)",
            name="confirmation_consistent",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    step_key: Mapped[str] = mapped_column(String(20))
    is_confirmed: Mapped[bool] = mapped_column(default=False, server_default="false")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Snapshot digest makes edits to the source data invalidate its confirmation.
    source_signature: Mapped[str | None] = mapped_column(String(64))

    user: Mapped[User] = relationship(back_populates="onboarding_progress")
