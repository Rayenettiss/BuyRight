"""Tests for the M5-03 review fixes: payment_fit priority, raw similarity
floor, cheapest_in_category and English-only verdict reasons."""

from __future__ import annotations

import re
from decimal import Decimal

import pytest

from app.scoring.engine import MIN_RAW_SIMILARITY, payment_fit, score_products
from app.scoring.types import ReasonCode, Similarities, UserPreferenceInput
from app.verdict.engine import compute_verdict
from app.verdict.types import InstalmentOption, ProductCandidate, StretchVia, Verdict
from tests.scoring.test_engine import PHONES, TVS, ctx, item, wanted

PLAN = InstalmentOption(Decimal("100"), 12, Decimal("1200"))


def codes(result):
    return [r.code for r in result.reasons]


# ── 1. payment_fit priority ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("verdict", "via", "plan", "expected"),
    [
        (Verdict.STRETCH, StretchVia.PAYDAY, True, 75),
        (Verdict.STRETCH, StretchVia.PAYDAY, False, 50),
        (Verdict.STRETCH, StretchVia.INSTALMENT, True, 75),
        (Verdict.STRETCH, StretchVia.OVERSHOOT, True, 75),
        (Verdict.STRETCH, StretchVia.OVERSHOOT, False, 25),
        (Verdict.IN_BUDGET, None, False, 100),
        (Verdict.OVER_BUDGET, None, False, 0),
        (None, None, False, None),
    ],
)
def test_payment_fit_priority(verdict, via, plan, expected):
    assert payment_fit(verdict, via, has_instalment_plan=plan) == expected


def test_payday_with_plan_scores_75_and_lists_both_reasons_in_order():
    money = ctx(available="500", payday="800", max_inst="150")
    it = item(1, "900", context=money, plans=(PLAN,))
    assert it.verdict.stretch_via is StretchVia.PAYDAY  # verdict engine untouched

    result = score_products([it], UserPreferenceInput(), money)[1]

    assert result.breakdown.payment_fit == 75
    assert codes(result)[:2] == [ReasonCode.PAYABLE_AFTER_PAYDAY, ReasonCode.INSTALMENT_FITS]
    assert result.reasons[1].text == "Payable in 12 x 100 DT/month"


def test_payday_without_plan_scores_50():
    money = ctx(available="500", payday="800", max_inst="150")

    result = score_products([item(1, "900", context=money)], UserPreferenceInput(), money)[1]

    assert result.breakdown.payment_fit == 50
    assert ReasonCode.INSTALMENT_FITS not in codes(result)


# ── 2. raw similarity floor ──────────────────────────────────────────


def _two_tvs_and_sofa(raw_tv: float):
    """A sofa wanted product (category 9) and two TVs; TV 1 is the best match."""
    sofa = wanted(1, "Sofa", category=9, low="100", high="900")
    prefs = UserPreferenceInput(wanted=(sofa,))
    inputs = [item(1, "500", category=TVS), item(2, "600", category=TVS)]
    sims = Similarities(wanted={1: {1: raw_tv, 2: 0.10}})
    return inputs, prefs, sims


@pytest.mark.parametrize(
    ("raw", "expect_match"),
    [(MIN_RAW_SIMILARITY - 0.10, False), (MIN_RAW_SIMILARITY - 0.01, False), (MIN_RAW_SIMILARITY, True), (0.85, True)],
)
def test_raw_similarity_floor_for_unrelated_category(raw, expect_match):
    inputs, prefs, sims = _two_tvs_and_sofa(raw)

    result = score_products(inputs, prefs, ctx(), sims)[1]

    assert (ReasonCode.MATCHES_WANTED in codes(result)) is expect_match
    assert (ReasonCode.IN_PRICE_RANGE in codes(result)) is expect_match


def test_tv_never_gets_the_sofa_price_range():
    inputs, prefs, sims = _two_tvs_and_sofa(MIN_RAW_SIMILARITY - 0.10)

    result = score_products(inputs, prefs, ctx(), sims)[1]

    assert all("Sofa" not in r.text for r in result.reasons)


def test_same_category_wanted_product_still_gives_the_range_reason():
    prefs = UserPreferenceInput(wanted=(wanted(1, "iPhone", category=PHONES, low="100", high="900"),))
    inputs = [item(1, "500"), item(2, "600")]
    sims = Similarities(wanted={1: {1: 0.30, 2: 0.10}})  # weak raw similarity

    result = score_products(inputs, prefs, ctx(), sims)[1]

    assert ReasonCode.IN_PRICE_RANGE in codes(result)
    assert ReasonCode.MATCHES_WANTED not in codes(result)  # raw < MIN_RAW_SIMILARITY


# ── 3. cheapest_in_category ──────────────────────────────────────────


def test_only_the_cheapest_of_many_distinct_prices_gets_the_reason():
    over = ctx(available="10")
    inputs = [item(i, str(100 + i), context=over) for i in range(1, 251)]

    results = score_products(inputs, UserPreferenceInput(), over)

    with_reason = [pid for pid, r in results.items() if ReasonCode.CHEAPEST_IN_CATEGORY in codes(r)]
    assert with_reason == [1]
    # rank 2 of 250 rounds to value 100 but is not the cheapest
    assert results[2].breakdown.value_for_price == 100


def test_cheapest_ties_share_the_reason_and_single_price_has_none():
    over = ctx(available="10")
    tied = score_products(
        [item(1, "100", context=over), item(2, "100", context=over), item(3, "200", context=over)],
        UserPreferenceInput(),
        over,
    )
    same = score_products(
        [item(1, "100", context=over), item(2, "100", context=over)], UserPreferenceInput(), over
    )

    assert codes(tied[1]) == codes(tied[2]) == [ReasonCode.CHEAPEST_IN_CATEGORY]
    assert codes(tied[3]) == []
    assert codes(same[1]) == []


# ── 4. one language ──────────────────────────────────────────────────

FRENCH = re.compile(
    r"produit|disponible|Complétez|budget pour|dépasse|Épargne|négatif|mensualité|"
    r"versement|limite restante|\bmois\b|\bVotre\b|\bvotre\b",
)


@pytest.mark.parametrize(
    "context",
    [
        ctx(has_budget=False),
        ctx(available="-50"),
        ctx(available="1000", limit="800"),  # in budget with a limit
        ctx(available="500", payday="800"),  # stretch, payday
        ctx(available="500", max_inst="150"),  # stretch, instalment
        ctx(available="500"),  # stretch, small overshoot
        ctx(available="100"),  # over budget
    ],
)
@pytest.mark.parametrize("price", ["90", "550", "900", "5000"])
def test_verdict_reasons_contain_no_french(context, price):
    plans = (PLAN,) if context.max_instalment else ()
    result = compute_verdict(context, ProductCandidate(price=Decimal(price), instalment_options=plans))

    assert result.reason
    assert not FRENCH.search(result.reason), result.reason
