"""Domain types for the scoring engine.

Plain frozen dataclasses with no database, Qdrant or framework dependency,
like ``app.verdict.types``. The calling layer (``app.services.recommendations``)
turns rows and vector-search hits into these inputs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from app.verdict.types import VerdictResult

# ── Engine inputs ────────────────────────────────────────────────────


@dataclass(frozen=True)
class WantedInput:
    """A product the user said they want (onboarding step 3)."""

    id: int
    label: str
    category_id: int | None
    price_min: Decimal | None  # None = open bound
    price_max: Decimal | None


@dataclass(frozen=True)
class WishlistInput:
    """A product the user saved (M7-07)."""

    product_id: int
    category_id: int
    brand: str | None
    saved_price: Decimal | None  # price when saved, None if unknown


@dataclass(frozen=True)
class UserPreferenceInput:
    """What the user told us they like, read-only input of the engine.

    Past purchases only matter through their vector similarities, so they are
    not listed here (see :class:`Similarities`).
    """

    category_ids: frozenset[int] = frozenset()
    wanted: tuple[WantedInput, ...] = ()
    wishlist: tuple[WishlistInput, ...] = ()


@dataclass(frozen=True)
class Similarities:
    """Best chunk similarity (0-1) between the user's labels and each product.

    A product missing from a mapping has similarity 0. ``None`` for the whole
    object (see ``score_products``) means vectors were not available.

    Attributes:
        wanted: ``{wanted product id: {product id: similarity}}``, one entry
            per wanted product that was searched.
        purchases: ``{product id: similarity}``, already the best over all
            past-purchase labels; ``None`` when the user has no past purchase.
    """

    wanted: Mapping[int, Mapping[int, float]]
    purchases: Mapping[int, float] | None = None


@dataclass(frozen=True)
class ProductScoreInput:
    """One product of the scored set, on its best offer."""

    product_id: int
    category_id: int
    category_name: str
    price: Decimal  # price of the best offer across all active shops
    verdict: VerdictResult  # verdict computed on that same offer
    brand: str | None = None


# ── Engine outputs ───────────────────────────────────────────────────


class ReasonCode(StrEnum):
    WITHIN_BUDGET = "within_budget"
    PAYABLE_AFTER_PAYDAY = "payable_after_payday"
    INSTALMENT_FITS = "instalment_fits"
    MATCHES_WANTED = "matches_wanted"
    IN_PRICE_RANGE = "in_price_range"
    MATCHES_CATEGORY = "matches_category"
    CHEAPEST_IN_CATEGORY = "cheapest_in_category"
    SIMILAR_TO_WISHLIST = "similar_to_wishlist"


@dataclass(frozen=True)
class Reason:
    code: ReasonCode
    text: str  # English, shown as is


@dataclass(frozen=True)
class ScoreBreakdown:
    """The four equal criteria of rule 15, each 0-100.

    ``payment_fit`` and ``budget_fit`` are ``None`` when the user has no
    budget (rule 20).
    """

    need_match: int
    payment_fit: int | None
    value_for_price: int
    budget_fit: int | None


@dataclass(frozen=True)
class ScoreResult:
    score: int  # 0-100
    breakdown: ScoreBreakdown
    reasons: tuple[Reason, ...]  # at most MAX_REASONS, strongest first
