"""Search history (M6-05): every search a user runs, with the products it found.

A search is saved when it starts (``create_search``) and its results are
replaced each time the ranked list changes (``save_search_results``), because
search results arrive in two waves: instant results first, then live finds.
"""

from __future__ import annotations

import enum
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy import CheckConstraint, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin
from app.models.enums import text_enum

if TYPE_CHECKING:
    from app.models.catalog import Product


class SearchType(enum.StrEnum):
    TEXT = "text"
    PHOTO = "photo"


class SearchHistory(TimestampMixin, Base):
    __tablename__ = "search_history"
    __table_args__ = (
        CheckConstraint("result_count >= 0", name="result_count_nonneg"),
        CheckConstraint("length(trim(label)) > 0", name="label_nonempty"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[SearchType] = mapped_column(
        text_enum(SearchType, "search_type"),
        default=SearchType.TEXT,
        server_default=SearchType.TEXT.name,
    )
    # The text the user typed; None for a photo-only search.
    query: Mapped[str | None] = mapped_column(String(500))
    # What the history list shows: the query, or a short label for a photo search.
    label: Mapped[str] = mapped_column(String(200))
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL")
    )
    # The form filters, so re-opening the search reproduces it. Keys (all optional):
    # min_price, max_price (strings), shop_ids (list[int]), match ("exact"|"similar"),
    # min_similarity (float), mode ("new"|"existing"), max_price_used (string),
    # max_price_source ("user"|"spendable_now"|"none"). Room for m7-08: include_brands,
    # exclude_brands, must_have.
    filters: Mapped[dict | None] = mapped_column(JSONB)
    # Every product the search found, even past the stored results cap.
    result_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    results: Mapped[list[SearchResult]] = relationship(
        back_populates="search",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="SearchResult.rank",
    )


class SearchResult(Base):
    __tablename__ = "search_results"
    __table_args__ = (CheckConstraint("rank >= 1", name="rank_positive"),)

    search_id: Mapped[int] = mapped_column(
        ForeignKey("search_history.id", ondelete="CASCADE"), primary_key=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    rank: Mapped[int] = mapped_column(Integer)  # 1 = best match
    # Price of the best offer when the search ran; None if none was usable then.
    price_at_search: Mapped[Decimal | None]

    search: Mapped[SearchHistory] = relationship(back_populates="results")
    product: Mapped[Product] = relationship()

