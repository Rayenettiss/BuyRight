"""Wishlist affinity and its score bonus (M7-07).

Pure inputs and assertions: no database, no Qdrant, no vectors.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.scoring.engine import (
    MAX_REASONS,
    WISHLIST_BONUS_MAX,
    score_products,
    wishlist_affinity,
)
from app.scoring.types import (
    ProductScoreInput,
    ReasonCode,
    UserPreferenceInput,
    WantedInput,
    WishlistInput,
)
from app.verdict.engine import compute_verdict
from app.verdict.types import FinancialContext, ProductCandidate

PHONES, TVS = 1, 2
TEXT = "Similar to a product in your wishlist"


def ctx(*, has_budget: bool = True) -> FinancialContext:
    return FinancialContext(
        has_budget=has_budget,
        available_amount=Decimal("1000"),
        monthly_limit_remaining=None,
        next_payday_amount=Decimal("0"),
        max_instalment=Decimal("0"),
        monthly_remainder=Decimal("0"),
    )


def item(
    pid: int,
    price: str,
    *,
    category: int = PHONES,
    brand: str | None = None,
    has_budget: bool = True,
) -> ProductScoreInput:
    return ProductScoreInput(
        product_id=pid,
        category_id=category,
        category_name={PHONES: "Phones", TVS: "TVs"}[category],
        price=Decimal(price),
        verdict=compute_verdict(
            ctx(has_budget=has_budget), ProductCandidate(price=Decimal(price))
        ),
        brand=brand,
    )


def saved(
    pid: int,
    *,
    category: int = PHONES,
    brand: str | None = None,
    price: str | None = None,
) -> WishlistInput:
    return WishlistInput(
        product_id=pid,
        category_id=category,
        brand=brand,
        saved_price=Decimal(price) if price is not None else None,
    )


def prefs(*wishlist: WishlistInput, **kwargs) -> UserPreferenceInput:
    return UserPreferenceInput(wishlist=tuple(wishlist), **kwargs)


def half_up_mean(values: list[int]) -> int:
    return int(
        (Decimal(sum(values)) / len(values)).quantize(
            Decimal(1), rounding=ROUND_HALF_UP
        )
    )


# ── wishlist_affinity ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("product", "wishlist", "prices", "expected"),
    [
        pytest.param(item(1, "1000"), [], {}, 0, id="empty wishlist"),
        pytest.param(
            item(1, "1000", brand="Samsung"),
            [saved(9, category=TVS, brand="Samsung", price="1000")],
            {},
            0,
            id="other category, same brand and price",
        ),
        pytest.param(item(1, "1000"), [saved(9)], {}, 50, id="category only"),
        pytest.param(
            item(1, "1000", brand="Samsung"),
            [saved(9, brand=" samsung ")],
            {},
            80,
            id="brand, case and spaces ignored",
        ),
        pytest.param(
            item(1, "1000", brand=None),
            [saved(9, brand="Samsung")],
            {},
            50,
            id="no brand here",
        ),
        pytest.param(
            item(1, "1000", brand="Samsung"),
            [saved(9, brand=None)],
            {},
            50,
            id="no brand there",
        ),
        pytest.param(
            item(1, "1100"), [saved(9, price="1000")], {}, 70, id="inside the band"
        ),
        pytest.param(
            item(1, "1300"), [saved(9, price="1000")], {}, 50, id="outside the band"
        ),
        pytest.param(item(1, "750"), [saved(9, price="1000")], {}, 70, id="lower edge"),
        pytest.param(
            item(1, "1250"), [saved(9, price="1000")], {}, 70, id="upper edge"
        ),
        pytest.param(
            item(1, "749"), [saved(9, price="1000")], {}, 50, id="just below the band"
        ),
        pytest.param(
            item(1, "1000", brand="Samsung"),
            [saved(9, brand="Samsung", price="1000")],
            {},
            100,
            id="category, brand and band",
        ),
        pytest.param(
            item(1, "1000"),
            [saved(1, brand="Samsung", price="1000")],
            {},
            0,
            id="only itself",
        ),
        pytest.param(
            item(1, "950"),
            [saved(9, price="2000")],
            {9: Decimal("900")},
            70,
            id="current price wins over the saved price",
        ),
        pytest.param(
            item(1, "950"),
            [saved(9, price="1000")],
            {9: Decimal("3000")},
            50,
            id="current price far away, saved price ignored",
        ),
        pytest.param(
            item(1, "1000", brand="Samsung"),
            [saved(8), saved(9, brand="Samsung", price="1000"), saved(7, category=TVS)],
            {},
            100,
            id="best of several items",
        ),
    ],
)
def test_wishlist_affinity(product, wishlist, prices, expected):
    assert wishlist_affinity(product, wishlist, prices) == expected


# ── bonus on the score ───────────────────────────────────────────────

# A wanted product with a price range that excludes everything, so that
# need_match is below 100 (category 0.3 * 100 + range 0.2 * 0 → 60).
WANTS_ELSEWHERE = WantedInput(
    id=1, label="x", category_id=PHONES, price_min=Decimal("5000"), price_max=None
)


@pytest.mark.parametrize("has_budget", [True, False])
def test_similar_product_gets_a_bounded_bonus(has_budget):
    inputs = [
        item(1, "500", brand="A", has_budget=has_budget),
        item(2, "520", brand="A", has_budget=has_budget),
    ]
    base = UserPreferenceInput(wanted=(WANTS_ELSEWHERE,))
    boosted = prefs(saved(1, brand="A"), wanted=(WANTS_ELSEWHERE,))
    context = ctx(has_budget=has_budget)

    before = score_products(inputs, base, context)[2]
    after = score_products(inputs, boosted, context)[2]

    assert before.breakdown.need_match == 60
    assert after.breakdown.need_match == 80  # 60 + 20 at affinity 100
    assert after.score >= before.score
    assert after.score - before.score <= (10 if not has_budget else 5)
    # the displayed breakdown still adds up to the displayed score
    criteria = [
        v
        for v in (
            after.breakdown.need_match,
            after.breakdown.payment_fit,
            after.breakdown.value_for_price,
            after.breakdown.budget_fit,
        )
        if v is not None
    ]
    assert after.score == half_up_mean(criteria)
    # every other criterion is untouched
    assert after.breakdown.payment_fit == before.breakdown.payment_fit
    assert after.breakdown.value_for_price == before.breakdown.value_for_price
    assert after.breakdown.budget_fit == before.breakdown.budget_fit


def test_bonus_is_proportional_to_the_affinity():
    inputs = [item(1, "500"), item(2, "2000")]  # category only: affinity 50
    base = UserPreferenceInput(wanted=(WANTS_ELSEWHERE,))
    after = score_products(inputs, prefs(saved(1), wanted=(WANTS_ELSEWHERE,)), ctx())[2]
    before = score_products(inputs, base, ctx())[2]
    assert after.breakdown.need_match - before.breakdown.need_match == int(
        WISHLIST_BONUS_MAX * 50 / 100
    )


def test_unrelated_product_is_identical_with_and_without_the_wishlist():
    inputs = [item(1, "500", brand="A"), item(2, "800", category=TVS, brand="A")]
    before = score_products(inputs, UserPreferenceInput(), ctx())
    after = score_products(inputs, prefs(saved(1, brand="A", price="500")), ctx())
    assert after[2] == before[2]


def test_an_empty_wishlist_changes_nothing():
    inputs = [item(1, "500"), item(2, "800")]
    assert score_products(inputs, prefs(), ctx()) == score_products(
        inputs, UserPreferenceInput(), ctx()
    )


def test_need_match_stays_capped_at_100():
    inputs = [item(1, "500", brand="A"), item(2, "520", brand="A")]
    liked = UserPreferenceInput(category_ids=frozenset({PHONES}))  # need_match 100
    after = score_products(
        inputs, prefs(saved(1, brand="A"), category_ids=liked.category_ids), ctx()
    )
    before = score_products(inputs, liked, ctx())
    assert after[2].breakdown.need_match == 100
    assert after[2].score == before[2].score


def test_the_engine_never_touches_the_verdict():
    inputs = [
        item(1, "500", brand="A"),
        item(2, "520", brand="A"),
        item(3, "2500", brand="A"),
    ]
    verdicts = [i.verdict for i in inputs]
    result = score_products(inputs, prefs(saved(1, brand="A")), ctx())
    assert [i.verdict for i in inputs] == verdicts
    assert all(
        a is b for a, b in zip([i.verdict for i in inputs], verdicts, strict=True)
    )
    assert not hasattr(result[3], "verdict")  # a score has no verdict


# ── reason ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("product", "reference", "shown"),
    [
        pytest.param(
            item(2, "500", brand="A"), item(1, "5000", brand="A"), True, id="brand: 80"
        ),
        pytest.param(item(2, "500"), item(1, "480"), True, id="price band: 70"),
        pytest.param(item(2, "500"), item(1, "5000"), False, id="category only: 50"),
        pytest.param(
            item(2, "500", category=TVS, brand="A"),
            item(1, "500", brand="A"),
            False,
            id="none",
        ),
    ],
)
def test_reason_is_shown_from_affinity_70(product, reference, shown):
    wishlist = saved(1, category=reference.category_id, brand=reference.brand)
    result = score_products([reference, product], prefs(wishlist), ctx())[2]
    codes = [r.code for r in result.reasons]
    assert (ReasonCode.SIMILAR_TO_WISHLIST in codes) is shown
    if shown:
        reason = next(
            r for r in result.reasons if r.code is ReasonCode.SIMILAR_TO_WISHLIST
        )
        assert reason.text == TEXT


def test_reason_comes_after_matches_wanted_and_before_the_price_range():
    wanted = WantedInput(
        id=1,
        label="Phone",
        category_id=PHONES,
        price_min=Decimal("400"),
        price_max=Decimal("600"),
    )
    inputs = [item(1, "300", brand="A"), item(2, "500", brand="A")]
    result = score_products(
        inputs, prefs(saved(1, brand="A"), wanted=(wanted,)), ctx()
    )[2]
    codes = [r.code for r in result.reasons]
    assert codes.index(ReasonCode.SIMILAR_TO_WISHLIST) < codes.index(
        ReasonCode.IN_PRICE_RANGE
    )
    assert len(result.reasons) <= MAX_REASONS


def test_never_more_than_three_reasons():
    wanted = WantedInput(
        id=1,
        label="Phone",
        category_id=PHONES,
        price_min=Decimal("400"),
        price_max=Decimal("600"),
    )
    inputs = [
        item(1, "300", brand="A"),
        item(2, "500", brand="A"),
        item(3, "900", brand="A"),
    ]
    result = score_products(
        inputs,
        prefs(saved(1, brand="A"), wanted=(wanted,), category_ids=frozenset({PHONES})),
        ctx(),
    )
    assert all(len(r.reasons) <= MAX_REASONS for r in result.values())


# ── ranking ──────────────────────────────────────────────────────────


def test_same_brand_as_a_saved_product_ranks_higher():
    # Same price, same category, only the brand differs; the user saved brand A.
    inputs = [
        item(1, "1000", brand="A"),  # the saved one
        item(2, "500", brand="A"),
        item(3, "500", brand="B"),
    ]
    result = score_products(
        inputs,
        prefs(saved(1, brand="A", price="2000"), wanted=(WANTS_ELSEWHERE,)),
        ctx(),
    )
    assert result[2].score > result[3].score
