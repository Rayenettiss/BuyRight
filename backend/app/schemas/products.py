"""Schemas for the user-facing product list (M5-04).

Unlike /catalog/products (public, raw catalog), /products is personal: each
product carries the verdict computed for the logged-in user's budget.
"""

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel

from app.schemas.catalog import OfferRead, ShopRead
from app.verdict.types import Verdict


class ProductSort(StrEnum):
    VERDICT = "verdict"  # rule 13: verdict, then score, then price (default)
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    SCORE = "score"  # highest score first; until scoring exists, falls back to verdict


class ProductListItem(BaseModel):
    id: int
    name: str
    brand: str | None
    category_id: int
    image_url: str | None
    # Cheapest available offer in an active shop: the one the verdict uses.
    price: Decimal
    currency: str
    offer_id: int
    product_url: str
    availability: str
    shop: ShopRead
    offers_count: int
    verdict: Verdict | None  # None when the user has no budget (rule 20)
    reason: str
    score: int | None  # filled in by the scoring task; None until then


class ProductListPage(BaseModel):
    items: list[ProductListItem]
    total: int
    page: int
    page_size: int
    # False → no verdicts; the frontend shows the "complete your budget" banner.
    has_budget: bool


class InstalmentOptionRead(BaseModel):
    monthly_amount: Decimal
    num_months: int
    total: Decimal


class ProductDetail(BaseModel):
    id: int
    catalog_key: str
    name: str
    brand: str | None
    description: str | None
    category_id: int
    specifications: dict | None
    image_url: str | None
    offers: list[OfferRead]  # every offer, including unavailable ones
    best_offer: OfferRead | None  # None when no shop has it available
    verdict: Verdict | None
    reason: str
    cash_allowed: bool
    months_to_save: int | None
    feasible_instalment: InstalmentOptionRead | None
    score: int | None
    has_budget: bool