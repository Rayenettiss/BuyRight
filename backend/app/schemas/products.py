"""Schemas for the user-facing product list (M5-04).

Unlike /catalog/products (public, raw catalog), /products is personal: each
product carries the verdict computed for the logged-in user's budget.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel

from app.schemas.catalog import OfferRead, ShopRead
from app.verdict.types import Verdict


class ProductSort(StrEnum):
    VERDICT = "verdict"  # rule 14: verdict, then score, then price (default)
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    SCORE = "score"  # highest score first, then the verdict order
    NEWEST = "newest"  # freshest offer (last_checked_at) first, then id
    RELEVANCE = "relevance"  # search only: best text match first, then the verdict order


class ScoreBreakdownRead(BaseModel):
    """The four equal criteria of the score (rule 15), each 0-100."""

    need_match: int
    payment_fit: int | None  # None without a budget (rule 20)
    value_for_price: int
    budget_fit: int | None  # None without a budget (rule 20)


class ReasonRead(BaseModel):
    code: str  # stable identifier, e.g. "within_budget"
    text: str  # English sentence, shown as is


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
    score: int | None  # 0-100 (rule 15)
    score_breakdown: ScoreBreakdownRead | None
    reasons: list[ReasonRead]  # up to 3, strongest first
    # When a shop last read one of its offers (the freshest); None if never read.
    last_seen_at: datetime | None
    # The price used for the verdict was read more than 24 hours ago (or never):
    # the product page checks it again before showing "Fits your budget" (M7-04).
    price_stale: bool = False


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
    score: int | None  # None when no shop has the product available
    score_breakdown: ScoreBreakdownRead | None
    reasons: list[ReasonRead]  # [] when no shop has the product available
    last_seen_at: datetime | None  # freshest offer's last_checked_at
    # Still older than 24 hours after this request: the shop could not be asked.
    price_stale: bool = False
    has_budget: bool