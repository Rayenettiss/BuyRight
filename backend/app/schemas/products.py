"""Schemas for the user-facing product list (M5-04).

Unlike /catalog/products (public, raw catalog), /products is personal: each
product carries the verdict computed for the logged-in user's budget.
"""

from datetime import date as date_type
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
    NAME_ASC = "name_asc"  # alphabetical by product name, then id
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


class BlockerRead(BaseModel):
    """What keeps a product from "Fits your budget", computed by the rules."""

    code: str  # monthly_limit | limit_reached | available | available_and_limit | negative_available
    text: str  # short card line, numbers included
    amount: Decimal | None = None  # limit left, or the shortfall (see VerdictResult)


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
    blocker: BlockerRead | None = None  # None when it fits, or without a budget (rule 20)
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


class AffordabilityRead(BaseModel):
    # now | payday | saving | limit_reset | limit_too_low | cannot_save | no_payday
    code: str
    date: date_type | None = None
    months: int | None = None  # paydays to wait (0: now)
    text: str


class InstalmentSimulationRead(BaseModel):
    months: int
    monthly_amount: Decimal
    total: Decimal
    first_payment_on: date_type
    last_payment_on: date_type
    within_max_instalment: bool
    within_available: bool
    within_monthly_limit: bool
    within_remainder: bool
    fits: bool
    # max_instalment_not_set | max_instalment | available | monthly_limit | remainder
    blocked_by: str | None = None
    text: str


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
    # None: no budget (rule 20) or no available offer. Detail only, not on list cards.
    affordable_from: AffordabilityRead | None = None
    instalment_simulation: list[InstalmentSimulationRead] = []

# ── Advice (GET /products/{id}/advice) ───────────────────────────────


class AdviceFactRead(BaseModel):
    # fits_now, wait_for_payday, instalment_plan, save_for, cannot_save, over_limit, no_budget
    code: str
    text: str
    amount: Decimal | None = None
    date: date_type | None = None  # payday, or the day it becomes affordable
    months: int | None = None
    fits: bool | None = None  # instalment plan under the largest accepted instalment


class SpecDifferenceRead(BaseModel):
    name: str
    this: str | None
    other: str | None


class AlternativeRead(BaseModel):
    kind: str  # same_price, cheaper_fit, upgrade
    product: ProductListItem
    price_difference: Decimal  # the alternative's price minus this product's price
    similarity: float | None
    spec_differences: list[SpecDifferenceRead]


class ProductAdvice(BaseModel):
    product_id: int
    has_budget: bool
    # Written by AI from the facts below ("ai"), or the fixed template ("template").
    explanation: str
    explanation_source: str
    facts: list[AdviceFactRead]
    alternatives: list[AlternativeRead]
