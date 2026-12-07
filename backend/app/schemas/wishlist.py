"""Schemas for the wishlist (M6-06)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.products import ReasonRead, ScoreBreakdownRead
from app.verdict.types import Verdict


class WishlistAdd(BaseModel):
    product_id: int = Field(gt=0)


class WishlistItemRead(BaseModel):
    id: int
    product_id: int
    saved_at: datetime
    name: str
    brand: str | None
    category_id: int
    image_url: str | None

    # Price kept from the day it was saved, and today's best offer.
    saved_price: Decimal | None
    price: Decimal | None  # None when no active shop has it any more
    currency: str | None
    # price - saved_price (negative = cheaper now); None if either is missing.
    price_change: Decimal | None
    price_changed: bool

    # How to buy it: today's best offer.
    available: bool  # False → the frontend shows "Unavailable"
    shop_name: str | None
    product_url: str | None

    # Why it suits the user, recomputed for today's budget.
    verdict: Verdict | None  # None when unavailable or without a budget (rule 20)
    reason: str
    score: int | None
    score_breakdown: ScoreBreakdownRead | None
    reasons: list[ReasonRead]


class WishlistPage(BaseModel):
    items: list[WishlistItemRead]
    total: int
    has_budget: bool


class WishlistIds(BaseModel):
    """Saved product ids, so product cards can show a filled heart."""

    product_ids: list[int]
