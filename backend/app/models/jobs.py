from __future__ import annotations

import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin
from app.models.enums import text_enum

if TYPE_CHECKING:
    from app.models.catalog import Shop
    from app.models.user import User


class JobStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


class JobKind(enum.StrEnum):
    SCAN = "scan"  # reads the shops the user picked (first scan, rescan)
    SEARCH = "search"  # reads the chosen shops for the words of one search


class ShopTaskStatus(enum.StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class ScrapeJob(TimestampMixin, Base):
    __tablename__ = "scrape_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[JobStatus] = mapped_column(
        text_enum(JobStatus, "job_status"),
        default=JobStatus.PENDING,
        server_default=JobStatus.PENDING.name,
    )
    kind: Mapped[JobKind] = mapped_column(
        text_enum(JobKind, "job_kind"),
        default=JobKind.SCAN,
        server_default=JobKind.SCAN.name,
    )
    # Search jobs only: the words searched and the history row to refresh at the end.
    query: Mapped[str | None] = mapped_column(String(500))
    search_id: Mapped[int | None] = mapped_column(
        ForeignKey("search_history.id", ondelete="SET NULL"), index=True
    )
    total_products: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship()
    shop_tasks: Mapped[list[ShopTask]] = relationship(
        back_populates="job", cascade="all, delete-orphan", passive_deletes=True
    )


class ShopTask(TimestampMixin, Base):
    __tablename__ = "shop_tasks"
    __table_args__ = (
        CheckConstraint("products_found >= 0", name="products_found_nonneg"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(
        ForeignKey("scrape_jobs.id", ondelete="CASCADE"), index=True
    )
    shop_id: Mapped[int] = mapped_column(
        ForeignKey("shops.id", ondelete="CASCADE"), index=True
    )
    status: Mapped[ShopTaskStatus] = mapped_column(
        text_enum(ShopTaskStatus, "shop_task_status"),
        default=ShopTaskStatus.PENDING,
        server_default=ShopTaskStatus.PENDING.name,
    )
    products_found: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    job: Mapped[ScrapeJob] = relationship(back_populates="shop_tasks")
    shop: Mapped[Shop] = relationship()
