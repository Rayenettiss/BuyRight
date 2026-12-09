"""Recommendation score for the personal product list (M5-03, rule 15).

This layer reads the user's preferences and wishlist (M7-07), asks Qdrant how close the user's
labels are to each product, and feeds the pure engine in ``app.scoring``.
Every query is scoped to the given user (rule 19): one user's preferences
never change another user's scores.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import Protocol

from qdrant_client import QdrantClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.catalog import Product, ProductOffer
from app.models.profile import PastPurchase, WantedProduct, user_categories
from app.models.user import User
from app.models.wishlist import WishlistItem
from app.scoring.engine import score_products
from app.scoring.types import (
    ProductScoreInput,
    ScoreResult,
    Similarities,
    UserPreferenceInput,
    WantedInput,
    WishlistInput,
)
from app.services.embedder import Embedder
from app.services.similarity import label_similarities
from app.verdict.types import FinancialContext, VerdictResult

logger = logging.getLogger("app.recommendations")


class Rated(Protocol):
    """What the score needs from a rated product (see ``products.RatedProduct``)."""

    product: Product
    best_offer: ProductOffer | None
    result: VerdictResult


def load_preferences(
    db: Session, user: User
) -> tuple[UserPreferenceInput, list[WantedProduct], list[PastPurchase]]:
    """The user's selected categories, wishlist, wanted products and past purchases."""
    category_ids = frozenset(
        db.scalars(
            select(user_categories.c.category_id).where(user_categories.c.user_id == user.id)
        )
    )
    wanted_rows = list(
        db.scalars(
            select(WantedProduct)
            .where(WantedProduct.user_id == user.id)
            .order_by(WantedProduct.id)
        )
    )
    purchase_rows = list(
        db.scalars(
            select(PastPurchase).where(PastPurchase.user_id == user.id).order_by(PastPurchase.id)
        )
    )
    wishlist_rows = db.execute(
        select(
            WishlistItem.product_id,
            Product.category_id,
            Product.brand,
            WishlistItem.saved_price,
        )
        .join(Product, Product.id == WishlistItem.product_id)
        .where(WishlistItem.user_id == user.id)
        .order_by(WishlistItem.id)
    ).all()
    prefs = UserPreferenceInput(
        category_ids=category_ids,
        wanted=tuple(
            WantedInput(
                id=row.id,
                label=row.label,
                category_id=row.category_id,
                price_min=row.price_min,
                price_max=row.price_max,
            )
            for row in wanted_rows
        ),
        wishlist=tuple(
            WishlistInput(
                product_id=row.product_id,
                category_id=row.category_id,
                brand=row.brand,
                saved_price=row.saved_price,
            )
            for row in wishlist_rows
        ),
    )
    return prefs, wanted_rows, purchase_rows


def similarities_for(
    wanted_rows: Sequence[WantedProduct],
    purchase_rows: Sequence[PastPurchase],
    qdrant: QdrantClient | None,
    embedder: Embedder | None,
) -> Similarities | None:
    """Vector similarities of the user's labels, or ``None`` to score without them."""
    labels = [row.label for row in wanted_rows] + [row.label for row in purchase_rows]
    if not any(label.strip() for label in labels):
        return None  # nothing to compare: no embedding, no Qdrant call
    if qdrant is None or embedder is None:
        return None
    by_label = label_similarities(qdrant, embedder, labels)
    if by_label is None:
        return None

    wanted = {row.id: by_label.get(row.label.strip(), {}) for row in wanted_rows}
    purchases: dict[int, float] | None = None
    if purchase_rows:
        purchases = {}
        for row in purchase_rows:
            for product_id, score in by_label.get(row.label.strip(), {}).items():
                purchases[product_id] = max(score, purchases.get(product_id, 0.0))
    return Similarities(wanted=wanted, purchases=purchases)


def score_rated(
    db: Session,
    user: User,
    ctx: FinancialContext,
    rated: Sequence[Rated],
    qdrant: QdrantClient | None,
    embedder: Embedder | None,
) -> dict[int, ScoreResult]:
    """Scores of the whole scored set, ``{product_id: ScoreResult}``.

    *rated* must be the full set (every product with a usable offer, each on
    its best offer across all active shops), not a filtered page: prices are
    ranked per category and similarities normalised across it, so the score of
    a product must not depend on the filters of the request.
    """
    inputs = [
        ProductScoreInput(
            product_id=item.product.id,
            category_id=item.product.category_id,
            category_name=item.product.category.name,
            price=item.best_offer.price,
            verdict=item.result,
            brand=item.product.brand,
        )
        for item in rated
        if item.best_offer is not None
    ]
    if not inputs:
        return {}
    prefs, wanted_rows, purchase_rows = load_preferences(db, user)
    sims = similarities_for(wanted_rows, purchase_rows, qdrant, embedder)
    return score_products(inputs, prefs, ctx, sims)
