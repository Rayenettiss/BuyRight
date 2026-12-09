"""
Scoring engine: pure functions, no database, no Qdrant, no side effects.

Business rules implemented
--------------------------
=======  =============================================================
Rule 15  score = mean of four equal criteria, each 0-100:
         ``need_match``, ``payment_fit``, ``value_for_price``,
         ``budget_fit``.
Rule 20  No budget → ``payment_fit`` and ``budget_fit`` are ``None`` and
         the score is the mean of the two other criteria.
Rule 6   Negative available → ``payment_fit`` 0 (verdict over budget) and
         ``budget_fit`` 0.
Rule M7-07  Wishlist items raise ``need_match`` of similar products (same
         category, brand, price band) by a capped bonus; it never lowers a
         score and never changes a verdict.
=======  =============================================================

Rounding is **half up** everywhere (``Decimal`` ``ROUND_HALF_UP``): 62.5 → 63,
unlike Python's ``round`` which rounds half to even. Every criterion is
rounded to an int first, then the score is the rounded mean of those ints, so
the displayed breakdown always adds up to the displayed score.

The score only ranks and explains: the verdict is computed elsewhere and the
score never changes it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal

from app.core.money import format_dt
from app.verdict.types import FinancialContext, StretchVia, Verdict

from .types import (
    ProductScoreInput,
    Reason,
    ReasonCode,
    ScoreBreakdown,
    ScoreResult,
    Similarities,
    UserPreferenceInput,
    WantedInput,
    WishlistInput,
)

HUNDRED = Decimal(100)
FIFTY = Decimal(50)

# need_match: weights of its parts (a missing part is dropped, the rest rescaled).
WEIGHT_CATEGORY = Decimal("0.3")
WEIGHT_SEMANTIC = Decimal("0.5")
WEIGHT_RANGE = Decimal("0.2")

#: Normalised wanted-product similarity from which "matches_wanted" is shown.
MATCHES_WANTED_THRESHOLD = Decimal("0.7")

#: Raw cosine similarity under which a wanted product is not considered close:
#: it neither gives "matches_wanted" nor lends its price range, unless it shares
#: the product's category. Min-max normalisation alone would let the least bad
#: match of an unrelated set look good. The value depends on the embedding model:
#: 0.45 is the starting point for paraphrase-multilingual-mpnet-base-v2, whose
#: scores run lower than e5's (check it with index_catalog --query on real data).
MIN_RAW_SIMILARITY = 0.45

#: payment_fit by how the product is reachable.
PAYMENT_FIT_CASH = 100
PAYMENT_FIT_INSTALMENT = 75
PAYMENT_FIT_PAYDAY = 50
PAYMENT_FIT_OVERSHOOT = 25
PAYMENT_FIT_OVER_BUDGET = 0

MAX_REASONS = 3

# M7-07 wishlist affinity (0-100) of a product to the products the user saved.
WISHLIST_CATEGORY = 50  # same category (required for any affinity)
WISHLIST_BRAND = 30  # + same brand
WISHLIST_PRICE_BAND = 20  # + price within PRICE_BAND of the saved product's
PRICE_BAND = Decimal("0.25")
#: Most that the wishlist adds to ``need_match`` (at affinity 100).
WISHLIST_BONUS_MAX = Decimal(20)
#: Affinity from which "similar_to_wishlist" is shown (category + brand or band).
WISHLIST_REASON_THRESHOLD = 70


# ── Public API ───────────────────────────────────────────────────────


def score_products(
    inputs: Sequence[ProductScoreInput],
    prefs: UserPreferenceInput,
    ctx: FinancialContext,
    sims: Similarities | None = None,
) -> dict[int, ScoreResult]:
    """Score every product of the scored set (``{product_id: ScoreResult}``).

    The set matters: ``value_for_price`` ranks prices inside each category and
    the semantic similarities are min-max normalised across it, so callers must
    always pass the same set (every product with a usable offer), whatever the
    filters of the list they are building.

    Parameters
    ----------
    inputs:
        The scored set, each product on its best offer.
    prefs:
        The user's selected categories and wanted products.
    ctx:
        The user's financial snapshot (same one the verdicts came from).
    sims:
        Vector similarities of the user's labels, or ``None`` when vectors
        are unavailable: the semantic part of ``need_match`` is then dropped.
    """
    value_by_product = _value_for_price(inputs)
    cheapest_prices = _cheapest_prices(inputs)
    sem = _normalised_similarities(inputs, prefs, sims)
    prices = {i.product_id: i.price for i in inputs}

    results: dict[int, ScoreResult] = {}
    for item in inputs:
        pid = item.product_id
        need = _need_match(item, prefs, sims, sem)
        affinity = wishlist_affinity(item, prefs.wishlist, prices)
        if affinity:
            need = replace(
                need,
                value=min(HUNDRED, need.value + WISHLIST_BONUS_MAX * affinity / HUNDRED),
                wishlist_affinity=affinity,
            )
        payment = payment_fit(
            item.verdict.verdict,
            item.verdict.stretch_via,
            has_instalment_plan=item.verdict.feasible_instalment is not None,
        )
        budget = budget_fit(item.price, ctx)
        value = value_by_product[pid]

        breakdown = ScoreBreakdown(
            need_match=_to_int(need.value),
            payment_fit=payment,
            value_for_price=_to_int(value),
            budget_fit=budget,
        )
        results[pid] = ScoreResult(
            score=_mean_score(breakdown),
            breakdown=breakdown,
            reasons=_reasons(item, ctx, need, cheapest_prices),
        )
    return results


def wishlist_affinity(
    item: ProductScoreInput,
    wishlist: Sequence[WishlistInput],
    prices: Mapping[int, Decimal],
) -> int:
    """How close a product is to what the user saved, 0-100 (M7-07).

    Best over the wishlist items other than the product itself. Different
    category: 0. Same category: 50, +30 for the same brand (case-insensitive),
    +20 when the price is within 25 % of the saved product's. That product's
    reference price is its current best price (``prices``, the scored set),
    else the price it had when saved. Attribute based on purpose: it works
    without vectors.
    """
    brand = (item.brand or "").strip().casefold()
    best = 0
    for saved in wishlist:
        if saved.product_id == item.product_id or saved.category_id != item.category_id:
            continue
        affinity = WISHLIST_CATEGORY
        saved_brand = (saved.brand or "").strip().casefold()
        if brand and brand == saved_brand:
            affinity += WISHLIST_BRAND
        ref = prices.get(saved.product_id, saved.saved_price)
        if ref is not None and ref * (1 - PRICE_BAND) <= item.price <= ref * (1 + PRICE_BAND):
            affinity += WISHLIST_PRICE_BAND
        best = max(best, affinity)
    return best


def payment_fit(
    verdict: Verdict | None,
    via: StretchVia | None,
    *,
    has_instalment_plan: bool = False,
) -> int | None:
    """How comfortably the product can be paid (``None`` without a budget).

    A STRETCH with a feasible instalment plan scores 75 whatever ``via`` says
    (the verdict engine reports payday first, but a plan is the surer way to
    pay). Without a plan: payday 50, anything else 25.
    """
    if verdict is None:
        return None
    if verdict is Verdict.IN_BUDGET:
        return PAYMENT_FIT_CASH
    if verdict is Verdict.STRETCH:
        if has_instalment_plan or via is StretchVia.INSTALMENT:
            return PAYMENT_FIT_INSTALMENT
        if via is StretchVia.PAYDAY:
            return PAYMENT_FIT_PAYDAY
        return PAYMENT_FIT_OVERSHOOT  # overshoot, or an unknown reason
    return PAYMENT_FIT_OVER_BUDGET


def budget_fit(price: Decimal, ctx: FinancialContext) -> int | None:
    """How much of the money available today the price takes (rule 15).

    ``C`` is the available amount, capped by the remaining monthly limit.
    With ``r = price / C``: 100 - 50r up to r = 1 (100 for a free product, 50
    for one that takes everything), then falling to 0 at r = 2. A non-positive
    ``C`` (rule 6, or a spent limit) gives 0. ``None`` without a budget.
    """
    if not ctx.has_budget:
        return None
    capacity = ctx.available_amount
    if ctx.monthly_limit_remaining is not None:
        capacity = min(capacity, ctx.monthly_limit_remaining)
    if capacity <= 0:
        return 0
    ratio = price / capacity
    if ratio <= 1:
        value = HUNDRED - FIFTY * ratio
    elif ratio <= 2:
        value = FIFTY - FIFTY * (ratio - 1)
    else:
        value = Decimal(0)
    return _to_int(value)


# ── value_for_price (D2) ─────────────────────────────────────────────


def _value_for_price(inputs: Sequence[ProductScoreInput]) -> dict[int, Decimal]:
    """Price rank inside the category: cheapest 100, dearest 0, linear by rank.

    Ranks are taken over the *distinct* prices of the category, so equal prices
    share a value and the cheapest / dearest always get 100 / 0. A category
    whose products all cost the same (including a single product) gets 50.
    """
    prices_by_category: dict[int, set[Decimal]] = {}
    for item in inputs:
        prices_by_category.setdefault(item.category_id, set()).add(item.price)
    ranked = {cat: sorted(prices) for cat, prices in prices_by_category.items()}

    values: dict[int, Decimal] = {}
    for item in inputs:
        prices = ranked[item.category_id]
        if len(prices) == 1:
            values[item.product_id] = FIFTY
        else:
            rank = prices.index(item.price)
            values[item.product_id] = HUNDRED * (1 - Decimal(rank) / (len(prices) - 1))
    return values


def _cheapest_prices(inputs: Sequence[ProductScoreInput]) -> dict[int, Decimal]:
    """Lowest price of each category that has at least 2 distinct prices.

    Categories with a single price (or a single product) have no "cheapest".
    """
    prices_by_category: dict[int, set[Decimal]] = {}
    for item in inputs:
        prices_by_category.setdefault(item.category_id, set()).add(item.price)
    return {cat: min(prices) for cat, prices in prices_by_category.items() if len(prices) > 1}


# ── need_match ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Semantic:
    """Normalised (0-1) similarities of the scored set, per product."""

    wanted: dict[int, Decimal] | None  # None: no wanted product was searched
    purchases: dict[int, Decimal] | None  # None: no past purchase was searched


@dataclass(frozen=True)
class _Need:
    value: Decimal  # 0-100
    category_match: bool  # the product's category is one the user likes
    wanted_similarity: Decimal | None  # normalised, best over wanted products
    wanted_label: str | None  # best-matching wanted product, if it matched
    in_range_label: str | None  # wanted product whose price range contains the price
    wishlist_affinity: int = 0  # 0-100, similarity to the saved products (M7-07)


def _normalised_similarities(
    inputs: Sequence[ProductScoreInput],
    prefs: UserPreferenceInput,
    sims: Similarities | None,
) -> _Semantic:
    if sims is None:
        return _Semantic(wanted=None, purchases=None)

    wanted: dict[int, Decimal] | None = None
    if prefs.wanted and sims.wanted:
        wanted = _min_max(
            {
                item.product_id: max(
                    (sims.wanted.get(w.id, {}).get(item.product_id, 0.0) for w in prefs.wanted),
                    default=0.0,
                )
                for item in inputs
            }
        )
    purchases: dict[int, Decimal] | None = None
    if sims.purchases is not None:
        purchases = _min_max(
            {item.product_id: sims.purchases.get(item.product_id, 0.0) for item in inputs}
        )
    return _Semantic(wanted=wanted, purchases=purchases)


def _min_max(raw: dict[int, float]) -> dict[int, Decimal]:
    """Min-max normalise to 0-1 over the scored set.

    When every value is equal there is no spread to normalise: all products
    get 1 if the common value is positive (they all match equally), else 0.
    """
    if not raw:
        return {}
    values = {pid: Decimal(str(v)) for pid, v in raw.items()}
    low, high = min(values.values()), max(values.values())
    if high == low:
        same = Decimal(1) if high > 0 else Decimal(0)
        return dict.fromkeys(values, same)
    return {pid: (v - low) / (high - low) for pid, v in values.items()}


def _need_match(
    item: ProductScoreInput,
    prefs: UserPreferenceInput,
    sims: Similarities | None,
    sem: _Semantic,
) -> _Need:
    pid = item.product_id
    parts: list[tuple[Decimal, Decimal]] = []  # (weight, value 0-100)

    # cat: the product is in a category the user selected or wants something in.
    liked_categories = set(prefs.category_ids) | {
        w.category_id for w in prefs.wanted if w.category_id is not None
    }
    category_match = item.category_id in liked_categories
    if liked_categories:
        parts.append((WEIGHT_CATEGORY, HUNDRED if category_match else Decimal(0)))

    # sem: closeness to wanted products and to past purchases (equal halves;
    # a part without labels is dropped and the other one counts fully).
    sem_parts = [s[pid] for s in (sem.wanted, sem.purchases) if s is not None]
    if sem_parts:
        parts.append((WEIGHT_SEMANTIC, HUNDRED * sum(sem_parts) / len(sem_parts)))

    # range: is the price inside the range of the best-matching wanted product?
    wanted_hit = _best_wanted(item, prefs, sims)
    in_range_label = None
    if wanted_hit is not None and (
        wanted_hit.price_min is not None or wanted_hit.price_max is not None
    ):
        inside = (wanted_hit.price_min is None or item.price >= wanted_hit.price_min) and (
            wanted_hit.price_max is None or item.price <= wanted_hit.price_max
        )
        parts.append((WEIGHT_RANGE, HUNDRED if inside else Decimal(0)))
        if inside:
            in_range_label = wanted_hit.label

    if parts:
        total_weight = sum(weight for weight, _ in parts)
        value = sum(weight * v for weight, v in parts) / total_weight
    else:
        value = FIFTY  # no preference at all: neutral

    wanted_label = None
    wanted_similarity = None
    if sem.wanted is not None:
        wanted_similarity = sem.wanted[pid]
        best = _best_by_similarity(pid, prefs, sims)
        if best is not None and best[1] >= MIN_RAW_SIMILARITY:
            wanted_label = best[0].label
    return _Need(value, category_match, wanted_similarity, wanted_label, in_range_label)


def _best_by_similarity(
    pid: int, prefs: UserPreferenceInput, sims: Similarities | None
) -> tuple[WantedInput, float] | None:
    """The wanted product closest to this product, with its raw similarity
    (raw similarity > 0)."""
    if sims is None:
        return None
    best: WantedInput | None = None
    best_score = 0.0
    for wanted in prefs.wanted:  # ties keep the first one
        score = sims.wanted.get(wanted.id, {}).get(pid, 0.0)
        if score > best_score:
            best, best_score = wanted, score
    return (best, best_score) if best is not None else None


def _best_wanted(
    item: ProductScoreInput, prefs: UserPreferenceInput, sims: Similarities | None
) -> WantedInput | None:
    """Wanted product used for the price range.

    The closest one by vectors, accepted only when its raw similarity reaches
    ``MIN_RAW_SIMILARITY`` or it is in the product's category; otherwise (or
    without vectors) the first wanted product in the product's category, else
    ``None``.
    """
    by_vectors = _best_by_similarity(item.product_id, prefs, sims)
    if by_vectors is not None:
        wanted, raw = by_vectors
        if raw >= MIN_RAW_SIMILARITY or wanted.category_id == item.category_id:
            return wanted
    return next((w for w in prefs.wanted if w.category_id == item.category_id), None)


# ── reasons ──────────────────────────────────────────────────────────


def _reasons(
    item: ProductScoreInput,
    ctx: FinancialContext,
    need: _Need,
    cheapest_prices: dict[int, Decimal],
) -> tuple[Reason, ...]:
    """Up to MAX_REASONS true statements, strongest first.

    Order: how it is paid, then how well it matches the wishes, then price.
    """
    found: list[Reason] = []
    result = item.verdict

    if result.verdict is Verdict.IN_BUDGET:
        found.append(
            Reason(
                ReasonCode.WITHIN_BUDGET,
                f"Within your budget ({format_dt(ctx.available_amount)} DT available)",
            )
        )
    elif result.verdict is Verdict.STRETCH:
        if result.stretch_via is StretchVia.PAYDAY:
            found.append(
                Reason(ReasonCode.PAYABLE_AFTER_PAYDAY, "Affordable after your next payday")
            )
        plan = result.feasible_instalment
        if plan is not None:
            found.append(
                Reason(
                    ReasonCode.INSTALMENT_FITS,
                    f"Payable in {plan.num_months} x {format_dt(plan.monthly_amount)} DT/month",
                )
            )

    if (
        need.wanted_label is not None
        and need.wanted_similarity is not None
        and need.wanted_similarity >= MATCHES_WANTED_THRESHOLD
    ):
        found.append(
            Reason(ReasonCode.MATCHES_WANTED, f'Close to your wanted product "{need.wanted_label}"')
        )
    if need.wishlist_affinity >= WISHLIST_REASON_THRESHOLD:
        found.append(
            Reason(ReasonCode.SIMILAR_TO_WISHLIST, "Similar to a product in your wishlist")
        )
    if need.in_range_label is not None:
        found.append(
            Reason(ReasonCode.IN_PRICE_RANGE, f'Inside your price range for "{need.in_range_label}"')
        )
    if need.category_match:
        found.append(
            Reason(ReasonCode.MATCHES_CATEGORY, f"Matches your interest in {item.category_name}")
        )
    if cheapest_prices.get(item.category_id) == item.price:
        found.append(Reason(ReasonCode.CHEAPEST_IN_CATEGORY, f"Cheapest in {item.category_name}"))

    return tuple(found[:MAX_REASONS])


# ── rounding ─────────────────────────────────────────────────────────


def _to_int(value: Decimal) -> int:
    """Round half up to an int, kept inside 0-100."""
    rounded = int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return max(0, min(100, rounded))


def _mean_score(breakdown: ScoreBreakdown) -> int:
    """Rule 15: mean of the criteria that apply (rule 20 drops two), half up."""
    criteria = [
        v
        for v in (
            breakdown.need_match,
            breakdown.payment_fit,
            breakdown.value_for_price,
            breakdown.budget_fit,
        )
        if v is not None
    ]
    return _to_int(Decimal(sum(criteria)) / len(criteria))
