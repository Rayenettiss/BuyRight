"""Wishlist (M6-06).

Rules (fonctionnalités et règles de gestion, user journey §5):
- A saved product keeps its original price; the user is warned when today's
  price differs.
- Its verdict is recomputed for today's budget on every read.
- It stays in the wishlist, marked unavailable, when no shop sells it any more.
- Saved products feed the user's preferences: saving a product adds its
  category to the user's categories (removing it does not take the category
  away, since the user may have picked it themselves).
- Saved products also raise the score of similar products (M7-07, see
  app/scoring/engine.py).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models.catalog import Product, ProductOffer
from app.models.profile import user_categories
from app.models.user import User
from app.models.wishlist import WishlistItem
from app.services.embedder import Embedder
from app.services.products import (
    RatedProduct,
    best_offer,
    build_financial_context,
    rate,
    score_catalog,
    with_score,
)


@dataclass(frozen=True)
class RatedWishlistItem:
    item: WishlistItem
    rated: RatedProduct


def _feed_preferences(db: Session, user: User, category_id: int) -> None:
    """Adds the product's category to the user's categories if it is missing."""
    db.execute(
        pg_insert(user_categories)
        .values(user_id=user.id, category_id=category_id)
        .on_conflict_do_nothing()
    )


def add_item(db: Session, user: User, product_id: int) -> tuple[WishlistItem, bool]:
    """Saves a product; returns (item, created). Saving it twice is harmless."""
    existing = db.scalar(
        select(WishlistItem).where(
            WishlistItem.user_id == user.id, WishlistItem.product_id == product_id
        )
    )
    if existing is not None:
        return existing, False

    product = db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    )
    if product is None:
        raise AppError(404, "PRODUCT_NOT_FOUND", "Product not found", "product_id")

    offer = best_offer(product)
    item = WishlistItem(
        user_id=user.id,
        product_id=product.id,
        saved_price=offer.price if offer else None,
        saved_currency=offer.currency if offer else None,
    )
    db.add(item)
    _feed_preferences(db, user, product.category_id)
    db.commit()
    db.expire(user, ["categories"])
    return item, True


def remove_item(db: Session, user: User, product_id: int) -> None:
    item = db.scalar(
        select(WishlistItem).where(
            WishlistItem.user_id == user.id, WishlistItem.product_id == product_id
        )
    )
    if item is None:
        raise AppError(404, "WISHLIST_ITEM_NOT_FOUND", "This product is not in your wishlist")
    db.delete(item)
    db.commit()


def saved_product_ids(db: Session, user: User) -> list[int]:
    return list(
        db.scalars(
            select(WishlistItem.product_id)
            .where(WishlistItem.user_id == user.id)
            .order_by(WishlistItem.product_id)
        ).all()
    )


def list_items(
    db: Session,
    user: User,
    *,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> tuple[list[RatedWishlistItem], bool]:
    """Every saved product, newest first, with today's verdict, score and reasons.

    Returns (items, has_budget).
    """
    items = db.scalars(
        select(WishlistItem)
        .where(WishlistItem.user_id == user.id)
        .order_by(WishlistItem.created_at.desc(), WishlistItem.id.desc())
        .options(
            selectinload(WishlistItem.product)
            .selectinload(Product.offers)
            .selectinload(ProductOffer.shop)
        )
    ).all()
    ctx = build_financial_context(user, today)
    if not items:
        return [], ctx.has_budget

    rated = [rate(item.product, ctx) for item in items]
    if any(entry.best_offer is not None for entry in rated):
        scores = score_catalog(db, user, ctx, qdrant, embedder)
        rated = [with_score(entry, scores) for entry in rated]
    return [RatedWishlistItem(item, entry) for item, entry in zip(items, rated, strict=True)], (
        ctx.has_budget
    )
