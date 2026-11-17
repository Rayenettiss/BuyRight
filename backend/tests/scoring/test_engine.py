"""Table-driven tests for the scoring engine (rule 15).

No database, no Qdrant, no network: pure inputs and assertions.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.scoring.engine import (
    MAX_REASONS,
    budget_fit,
    payment_fit,
    score_products,
)
from app.scoring.types import (
    ProductScoreInput,
    ReasonCode,
    Similarities,
    UserPreferenceInput,
    WantedInput,
)
from app.verdict.engine import compute_verdict
from app.verdict.types import (
    FinancialContext,
    InstalmentOption,
    ProductCandidate,
    StretchVia,
    Verdict,
)

PHONES, TVS = 1, 2


def ctx(
    *,
    has_budget: bool = True,
    available: str = "1000",
    limit: str | None = None,
    payday: str = "0",
    max_inst: str = "0",
) -> FinancialContext:
    return FinancialContext(
        has_budget=has_budget,
        available_amount=Decimal(available),
        monthly_limit_remaining=Decimal(limit) if limit is not None else None,
        next_payday_amount=Decimal(payday),
        max_instalment=Decimal(max_inst),
        monthly_remainder=Decimal("0"),
    )


def item(
    pid: int,
    price: str,
    *,
    category: int = PHONES,
    name: str | None = None,
    context: FinancialContext | None = None,
    plans: tuple[InstalmentOption, ...] = (),
) -> ProductScoreInput:
    verdict = compute_verdict(
        context or ctx(), ProductCandidate(price=Decimal(price), instalment_options=plans)
    )
    return ProductScoreInput(
        product_id=pid,
        category_id=category,
        category_name=name or {PHONES: "Phones", TVS: "TVs"}[category],
        price=Decimal(price),
        verdict=verdict,
    )


def wanted(
    wid: int,
    label: str = "iPhone",
    *,
    category: int | None = PHONES,
    low: str | None = None,
    high: str | None = None,
) -> WantedInput:
    return WantedInput(
        id=wid,
        label=label,
        category_id=category,
        price_min=Decimal(low) if low is not None else None,
        price_max=Decimal(high) if high is not None else None,
    )


NO_PREFS = UserPreferenceInput()


def score_one(it, prefs=NO_PREFS, context=None, sims=None):
    return score_products([it], prefs, context or ctx(), sims)[it.product_id]


# ── budget_fit ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("price", "available", "limit", "expected"),
    [
        ("0", "1000", None, 100),  # free
        ("500", "1000", None, 75),  # r = 0.5
        ("1000", "1000", None, 50),  # r = 1: takes everything
        ("1500", "1000", None, 25),  # r = 1.5
        ("2000", "1000", None, 0),  # r = 2
        ("5000", "1000", None, 0),  # r > 2
        ("350", "1000", None, 83),  # 82.5 → half up
        ("500", "1000", "500", 50),  # the limit caps the capacity
        ("500", "400", "800", 38),  # available is the lower one: r = 1.25 → 37.5 → half up
        ("100", "0", None, 0),  # C = 0
        ("100", "-50", None, 0),  # rule 6: negative available
        ("100", "1000", "0", 0),  # limit spent
    ],
)
def test_budget_fit(price, available, limit, expected):
    assert budget_fit(Decimal(price), ctx(available=available, limit=limit)) == expected


def test_budget_fit_is_none_without_budget():
    assert budget_fit(Decimal("10"), ctx(has_budget=False)) is None


# ── payment_fit ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("verdict", "via", "expected"),
    [
        (None, None, None),
        (Verdict.IN_BUDGET, None, 100),
        (Verdict.STRETCH, StretchVia.INSTALMENT, 75),
        (Verdict.STRETCH, StretchVia.PAYDAY, 50),
        (Verdict.STRETCH, StretchVia.OVERSHOOT, 25),
        (Verdict.OVER_BUDGET, None, 0),
    ],
)
def test_payment_fit(verdict, via, expected):
    assert payment_fit(verdict, via) == expected


# ── value_for_price (D2) ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("prices", "expected"),
    [
        (["500"], [50]),  # one product in the category
        (["500", "900"], [100, 0]),
        (["500", "700", "900"], [100, 50, 0]),
        (["500", "500"], [50, 50]),  # all equal: nothing to rank
        (["500", "500", "900"], [100, 100, 0]),  # equal prices share a value
        (["500", "900", "900"], [100, 0, 0]),
        (["10", "20", "30", "40"], [100, 67, 33, 0]),
    ],
)
def test_value_for_price(prices, expected):
    inputs = [item(i, p) for i, p in enumerate(prices, start=1)]

    result = score_products(inputs, NO_PREFS, ctx())

    assert [result[i].breakdown.value_for_price for i in range(1, len(prices) + 1)] == expected


def test_value_for_price_ranks_inside_each_category():
    inputs = [item(1, "100"), item(2, "900"), item(3, "5000", category=TVS)]

    result = score_products(inputs, NO_PREFS, ctx())

    assert result[1].breakdown.value_for_price == 100
    assert result[2].breakdown.value_for_price == 0
    assert result[3].breakdown.value_for_price == 50  # alone in TVs


# ── need_match ───────────────────────────────────────────────────────


def need_of(it, prefs, sims=None, others=()):
    result = score_products([it, *others], prefs, ctx(), sims)
    return result[it.product_id].breakdown.need_match


def test_need_is_neutral_without_any_preference():
    assert need_of(item(1, "100"), NO_PREFS) == 50


@pytest.mark.parametrize(
    ("category", "expected"),
    [(PHONES, 100), (TVS, 0)],
)
def test_need_category_from_selected_categories(category, expected):
    prefs = UserPreferenceInput(category_ids=frozenset({PHONES}))

    assert need_of(item(1, "100", category=category), prefs) == expected


def test_need_category_from_a_wanted_products_category():
    prefs = UserPreferenceInput(wanted=(wanted(1, category=TVS),))

    assert need_of(item(1, "100", category=TVS), prefs) == 100
    assert need_of(item(2, "100", category=PHONES), prefs) == 0


def test_need_range_alone_is_dropped_without_bounds_and_scored_with_them():
    # No selected category: the wanted product's own category counts, so the
    # parts are cat (0.3) and range (0.2).
    inside = UserPreferenceInput(wanted=(wanted(1, low="100", high="200"),))
    no_bounds = UserPreferenceInput(wanted=(wanted(1),))

    assert need_of(item(1, "150"), inside) == 100  # cat 100, range 100
    assert need_of(item(1, "300"), inside) == 60  # cat 100 (0.3), range 0 (0.2)
    assert need_of(item(1, "300"), no_bounds) == 100  # range dropped, cat only


@pytest.mark.parametrize(
    ("low", "high", "price", "expected"),
    [
        ("100", "200", "100", 100),  # bounds are inclusive
        ("100", "200", "200", 100),
        ("100", "200", "99", 60),
        ("100", "200", "201", 60),
        (None, "200", "50", 100),  # open lower bound
        (None, "200", "250", 60),
        ("100", None, "5000", 100),  # open upper bound
        ("100", None, "99", 60),
    ],
)
def test_need_range_bounds(low, high, price, expected):
    prefs = UserPreferenceInput(wanted=(wanted(1, low=low, high=high),))

    assert need_of(item(1, price), prefs) == expected


def test_need_range_uses_the_same_category_wanted_without_vectors():
    prefs = UserPreferenceInput(
        wanted=(
            wanted(1, "TV", category=TVS, low="1000", high="2000"),
            wanted(2, "Phone", category=PHONES, low="100", high="200"),
        )
    )

    assert need_of(item(1, "150"), prefs) == 100  # judged on the phone range
    assert need_of(item(2, "150", category=TVS), prefs) == 60  # judged on the TV range


def test_need_range_uses_the_closest_wanted_product_by_vectors():
    prefs = UserPreferenceInput(
        wanted=(
            wanted(1, "Cheap phone", low="100", high="200"),
            wanted(2, "Fancy phone", low="900", high="1500"),
        )
    )
    sims = Similarities(wanted={1: {1: 0.2}, 2: {1: 0.9}})

    # Closest is the fancy phone: 150 DT is outside its range.
    assert need_of(item(1, "150"), prefs, sims) < 100
    # With only the cheap one close, the same price is inside.
    sims = Similarities(wanted={1: {1: 0.9}, 2: {1: 0.2}})
    assert need_of(item(1, "150"), prefs, sims) == 100


def test_need_semantic_is_min_max_normalised_over_the_scored_set():
    prefs = UserPreferenceInput(wanted=(wanted(1, category=None),))
    sims = Similarities(wanted={1: {1: 0.9, 2: 0.5, 3: 0.1}})
    inputs = [item(1, "100"), item(2, "100"), item(3, "100")]

    result = score_products(inputs, prefs, ctx(), sims)

    # only the sem part exists (no category, no bounds): need = normalised x 100
    assert [result[i].breakdown.need_match for i in (1, 2, 3)] == [100, 50, 0]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({1: 0.6, 2: 0.6}, 100),  # all equal and positive → 1.0
        ({}, 0),  # nothing found (all 0) → 0.0
        ({1: 0.0, 2: 0.0}, 0),
    ],
)
def test_need_semantic_min_max_with_equal_values(raw, expected):
    prefs = UserPreferenceInput(wanted=(wanted(1, category=None),))
    sims = Similarities(wanted={1: raw})

    result = score_products([item(1, "100"), item(2, "100")], prefs, ctx(), sims)

    assert result[1].breakdown.need_match == expected
    assert result[2].breakdown.need_match == expected


def test_need_semantic_averages_wanted_and_purchases():
    prefs = UserPreferenceInput(wanted=(wanted(1, category=None),))
    sims = Similarities(wanted={1: {1: 1.0, 2: 0.0}}, purchases={1: 0.0, 2: 1.0})

    result = score_products([item(1, "100"), item(2, "100")], prefs, ctx(), sims)

    assert result[1].breakdown.need_match == 50
    assert result[2].breakdown.need_match == 50


def test_need_semantic_without_purchases_rescales_to_wanted_only():
    prefs = UserPreferenceInput(wanted=(wanted(1, category=None),))
    sims = Similarities(wanted={1: {1: 1.0, 2: 0.0}}, purchases=None)

    result = score_products([item(1, "100"), item(2, "100")], prefs, ctx(), sims)

    assert result[1].breakdown.need_match == 100
    assert result[2].breakdown.need_match == 0


def test_need_semantic_with_purchases_only():
    sims = Similarities(wanted={}, purchases={1: 1.0, 2: 0.0})

    result = score_products([item(1, "100"), item(2, "100")], NO_PREFS, ctx(), sims)

    assert result[1].breakdown.need_match == 100
    assert result[2].breakdown.need_match == 0


def test_need_weights_combine_category_semantic_and_range():
    prefs = UserPreferenceInput(
        category_ids=frozenset({PHONES}),
        wanted=(wanted(1, low="100", high="200"),),
    )
    sims = Similarities(wanted={1: {1: 1.0, 2: 0.0}})
    inputs = [item(1, "150"), item(2, "500")]

    result = score_products(inputs, prefs, ctx(), sims)

    assert result[1].breakdown.need_match == 100  # 0.3 x 100 + 0.5 x 100 + 0.2 x 100
    # product 2: cat 100, sem 0, range 0 (500 outside, judged on the phone) → 30
    assert result[2].breakdown.need_match == 30


def test_need_without_vectors_drops_the_semantic_part():
    prefs = UserPreferenceInput(
        category_ids=frozenset({PHONES}),
        wanted=(wanted(1, low="100", high="200"),),
    )

    result = score_products([item(1, "150")], prefs, ctx(), sims=None)

    assert result[1].breakdown.need_match == 100  # cat and range only, rescaled
    assert not any(r.code is ReasonCode.MATCHES_WANTED for r in result[1].reasons)


# ── score: mean, rounding, rules 6 and 20 ────────────────────────────


def test_score_is_the_mean_of_the_four_criteria():
    prefs = UserPreferenceInput(category_ids=frozenset({PHONES}))
    low, high = item(1, "250"), item(2, "1000")

    result = score_products([low, high], prefs, ctx(available="1000"))

    # low: need 100, payment 100, value 100, budget 100 - 12.5 = 87.5 → 88
    assert result[1].breakdown.budget_fit == 88
    assert result[1].score == round((100 + 100 + 100 + 88) / 4)  # 97
    assert result[1].breakdown.payment_fit == 100
    # high: need 100, payment 100, value 0, budget 50
    assert result[2].score == 63  # mean 62.5 → half up


def test_score_rounds_half_up():
    # no budget: two criteria. need 50 (no preferences) and value 67 → 58.5 → 59
    no_budget = ctx(has_budget=False)
    inputs = [item(i, p, context=no_budget) for i, p in enumerate(["10", "20", "30", "40"], 1)]

    result = score_products(inputs, NO_PREFS, no_budget)

    assert result[2].breakdown.value_for_price == 67
    assert result[2].score == 59  # Python's round() would give 58


def test_rule_20_no_budget_gives_null_criteria_and_a_two_criteria_mean():
    no_budget = ctx(has_budget=False)
    inputs = [item(1, "100", context=no_budget), item(2, "900", context=no_budget)]

    result = score_products(inputs, NO_PREFS, no_budget)

    cheap = result[1]
    assert cheap.breakdown.payment_fit is None
    assert cheap.breakdown.budget_fit is None
    assert cheap.score == 75  # mean(need 50, value 100)
    assert result[2].score == 25  # mean(50, 0)


def test_rule_6_negative_available_zeroes_payment_and_budget_fit():
    negative = ctx(available="-100")

    result = score_products([item(1, "10", context=negative)], NO_PREFS, negative)

    breakdown = result[1].breakdown
    assert (breakdown.payment_fit, breakdown.budget_fit) == (0, 0)
    assert result[1].score == round((50 + 0 + 50 + 0) / 4)  # 25


def test_payment_fit_follows_the_verdict():
    plan = InstalmentOption(Decimal("100"), 12, Decimal("1200"))
    money = ctx(available="500", payday="800", max_inst="150")
    inputs = [
        item(1, "400", context=money),  # in budget
        item(2, "900", context=money),  # stretch, payday
        item(3, "5000", context=money, plans=(plan,)),  # stretch, instalment
        item(4, "560", context=ctx(available="500")),  # stretch, overshoot
        item(5, "9000", context=money),  # over budget
    ]

    result = score_products(inputs, NO_PREFS, money)

    assert [result[i].breakdown.payment_fit for i in range(1, 6)] == [100, 50, 75, 25, 0]


# ── reasons ──────────────────────────────────────────────────────────


def codes(result):
    return [r.code for r in result.reasons]


def test_reason_within_budget():
    result = score_one(item(1, "400"), context=ctx(available="1000"))

    reason = next(r for r in result.reasons if r.code is ReasonCode.WITHIN_BUDGET)
    assert reason.text == "Within your budget (1000 DT available)"


def test_reason_payable_after_payday():
    money = ctx(available="500", payday="800")

    result = score_one(item(1, "900", context=money), context=money)

    reason = next(r for r in result.reasons if r.code is ReasonCode.PAYABLE_AFTER_PAYDAY)
    assert reason.text == "Affordable after your next payday"


def test_reason_instalment_fits():
    money = ctx(available="100", max_inst="150")
    plan = InstalmentOption(Decimal("120"), 10, Decimal("1200"))

    result = score_one(item(1, "1200", context=money, plans=(plan,)), context=money)

    reason = next(r for r in result.reasons if r.code is ReasonCode.INSTALMENT_FITS)
    assert reason.text == "Payable in 10 x 120 DT/month"


def test_no_verdict_reason_for_overshoot_over_budget_or_no_budget():
    overshoot = ctx(available="500")
    assert not codes(score_one(item(1, "560", context=overshoot), context=overshoot))
    over = ctx(available="500")
    assert not codes(score_one(item(1, "9000", context=over), context=over))
    nothing = ctx(has_budget=False)
    assert not codes(score_one(item(1, "9000", context=nothing), context=nothing))


def test_reason_matches_wanted_needs_a_strong_normalised_similarity():
    prefs = UserPreferenceInput(wanted=(wanted(1, "iPhone 15", category=None),))
    # normalised: product 1 → 1.0, product 2 → 0.6, product 3 → 0
    sims = Similarities(wanted={1: {1: 1.0, 2: 0.6, 3: 0.0}})
    inputs = [item(i, "9000") for i in (1, 2, 3)]  # over budget: no verdict reason

    result = score_products(inputs, prefs, ctx(), sims)

    assert result[1].reasons[0].code is ReasonCode.MATCHES_WANTED
    assert result[1].reasons[0].text == 'Close to your wanted product "iPhone 15"'
    assert ReasonCode.MATCHES_WANTED not in codes(result[2])  # 0.6 < 0.7
    assert ReasonCode.MATCHES_WANTED not in codes(result[3])


def test_reason_in_price_range_names_the_wanted_product():
    prefs = UserPreferenceInput(wanted=(wanted(1, "Phone", low="100", high="200"),))

    result = score_one(item(1, "9000", context=ctx(available="10")), prefs, ctx(available="10"))
    assert ReasonCode.IN_PRICE_RANGE not in codes(result)

    result = score_one(item(1, "150", context=ctx(available="10")), prefs, ctx(available="10"))
    reason = next(r for r in result.reasons if r.code is ReasonCode.IN_PRICE_RANGE)
    assert reason.text == 'Inside your price range for "Phone"'


def test_reason_matches_category():
    prefs = UserPreferenceInput(category_ids=frozenset({TVS}))
    over = ctx(available="10")

    result = score_one(item(1, "5000", category=TVS, context=over), prefs, over)

    reason = next(r for r in result.reasons if r.code is ReasonCode.MATCHES_CATEGORY)
    assert reason.text == "Matches your interest in TVs"
    assert not codes(score_one(item(1, "5000", context=over), prefs, over))


def test_reason_cheapest_in_category_needs_more_than_one_product():
    over = ctx(available="10")
    alone = score_products([item(1, "100", context=over)], NO_PREFS, over)
    pair = score_products([item(1, "100", context=over), item(2, "200", context=over)], NO_PREFS, over)
    equal = score_products([item(1, "100", context=over), item(2, "100", context=over)], NO_PREFS, over)

    assert codes(alone[1]) == []  # value 50
    assert codes(pair[1]) == [ReasonCode.CHEAPEST_IN_CATEGORY]
    assert pair[1].reasons[0].text == "Cheapest in Phones"
    assert codes(pair[2]) == []
    assert codes(equal[1]) == []  # same price everywhere: value 50, nothing cheapest


def test_reasons_are_capped_and_ordered_strongest_first():
    money = ctx(available="1000")
    prefs = UserPreferenceInput(
        category_ids=frozenset({PHONES}),
        wanted=(wanted(1, "Phone", low="100", high="900"),),
    )
    sims = Similarities(wanted={1: {1: 1.0, 2: 0.0}})
    inputs = [item(1, "300", context=money), item(2, "800", context=money)]

    result = score_products(inputs, prefs, money, sims)

    # Product 1 qualifies for all five of: within_budget, matches_wanted,
    # in_price_range, matches_category, cheapest_in_category.
    assert MAX_REASONS == 3
    assert codes(result[1]) == [
        ReasonCode.WITHIN_BUDGET,
        ReasonCode.MATCHES_WANTED,
        ReasonCode.IN_PRICE_RANGE,
    ]


def test_every_reason_is_true_for_the_product_that_has_it():
    # product 2: not the cheapest, outside the wanted range, weak similarity
    over = ctx(available="10")
    prefs = UserPreferenceInput(wanted=(wanted(1, "Phone", low="100", high="200"),))
    sims = Similarities(wanted={1: {1: 1.0, 2: 0.1}})

    result = score_products([item(1, "150", context=over), item(2, "900", context=over)], prefs, over, sims)

    assert codes(result[2]) == [ReasonCode.MATCHES_CATEGORY]
