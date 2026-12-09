"""Wishlist (M6-06): products a user saved, each with the price it had then."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.catalog import Product


class WishlistItem(TimestampMixin, Base):
    __tablename__ = "wishlist_items"
    __table_args__ = (
        UniqueConstraint("user_id", "product_id", name="uq_wishlist_items_user_product"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    # Price of the best usable offer when saved (kept, rule: "garde son prix
    # d'origine"); None if no shop had the product available at that moment.
    saved_price: Mapped[Decimal | None]
    saved_currency: Mapped[str | None] = mapped_column(String(3))
    # What the notification check saw last time (M7-03); None until the first check.
    last_seen_price: Mapped[Decimal | None]
    last_seen_available: Mapped[bool | None]

    product: Mapped[Product] = relationship()
