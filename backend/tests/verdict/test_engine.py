"""
Table-driven tests for the verdict engine.

Every test case is a row in a ``pytest.mark.parametrize`` table.
No database, no I/O, no network — just pure inputs and assertions.

The test classes are organised by the business rule they validate:

* ``TestRule20``  — no budget → no verdict
* ``TestRule6``   — negative available → forced OVER_BUDGET
* ``TestRule10``  — IN_BUDGET
* ``TestRule11``  — STRETCH (after-payday / instalment / small overshoot)
* ``TestRule12``  — OVER_BUDGET (with months-to-save)
* ``TestRule16``  — cash payment toggle
* ``TestEdgeCases`` — boundary values, fractional amounts, custom tolerance
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.verdict.engine import compute_verdict
from app.verdict.types import (
    FinancialContext,
    InstalmentOption,
    ProductCandidate,
    Verdict,
)

# ── Helpers for concise test tables ──────────────────────────────────


def _ctx(
    *,
    has_budget: bool = True,
    available: str = "500",
    limit: str | None = "300",
    payday: str = "800",
    max_inst: str = "200",
    remainder: str = "400",
) -> FinancialContext:
    """Build a :class:`FinancialContext` from human-readable strings."""
    return FinancialContext(
        has_budget=has_budget,
        available_amount=Decimal(available),
        monthly_limit_remaining=(
            Decimal(limit) if limit is not None else None
        ),
        next_payday_amount=Decimal(payday),
        max_instalment=Decimal(max_inst),
        monthly_remainder=Decimal(remainder),
    )


def _product(
    price: str,
    *,
    instalments: tuple[InstalmentOption, ...] = (),
) -> ProductCandidate:
    """Build a :class:`ProductCandidate` from a price string."""
    return ProductCandidate(
        price=Decimal(price), instalment_options=instalments
    )


def _inst(monthly: str, months: int, total: str) -> InstalmentOption:
    """Shorthand for an :class:`InstalmentOption`."""
    return InstalmentOption(
        monthly_amount=Decimal(monthly),
        num_months=months,
        total=Decimal(total),
    )


# =====================================================================
# Rule 20 — no budget → no verdict
# =====================================================================


class TestRule20:
    """Without a configured budget, products appear without verdict."""

    @pytest.mark.parametrize("price", ["0", "100", "9999"])
    def test_no_verdict_regardless_of_price(self, price: str) -> None:
        result = compute_verdict(
            _ctx(has_budget=False), _product(price)
        )
        assert result.verdict is None
        assert result.cash_allowed is True
        assert "budget" in result.reason.lower()

    def test_no_budget_ignores_negative_available(self) -> None:
        """Rule 20 takes priority over rule 6."""
        result = compute_verdict(
            _ctx(has_budget=False, available="-500"), _product("100")
        )
        assert result.verdict is None


# =====================================================================
# Rule 6 — negative available → forced OVER_BUDGET
# =====================================================================


class TestRule6:
    """A negative available amount forces every product OVER_BUDGET."""

    @pytest.mark.parametrize(
        "available, price",
        [
            ("-1", "100"),
            ("-500", "50"),
            ("-0.01", "0"),
            ("-1000", "1"),
        ],
        ids=[
            "slightly negative",
            "very negative",
            "barely negative with free product",
            "deep negative",
        ],
    )
    def test_negative_available_gives_over_budget(
        self, available: str, price: str
    ) -> None:
        result = compute_verdict(
            _ctx(available=available), _product(price)
        )
        assert result.verdict is Verdict.OVER_BUDGET
        assert result.cash_allowed is False
        assert "negative" in result.reason

    def test_months_to_save_with_negative_available(self) -> None:
        """Shortfall includes the negative hole the user must climb out of."""
        # price=100, available=-200, remainder=100
        # shortfall = 100 - (-200) = 300 → ceil(300/100) = 3
        result = compute_verdict(
            _ctx(available="-200", remainder="100"), _product("100")
        )
        assert result.months_to_save == 3


# =====================================================================
# Rule 10 — IN_BUDGET
# =====================================================================


class TestRule10:
    """price ≤ available AND price ≤ remaining limit → IN_BUDGET."""

    @pytest.mark.parametrize(
        "desc, available, limit, price",
        [
            ("well within both", "500", "300", "100"),
            ("exactly at available", "500", "600", "500"),
            ("exactly at limit", "500", "200", "200"),
            ("exactly at both", "300", "300", "300"),
            ("zero price", "500", "300", "0"),
            ("no limit set", "500", None, "400"),
            ("no limit and price equals available", "500", None, "500"),
        ],
    )
    def test_in_budget(
        self, desc: str, available: str, limit: str | None, price: str
    ) -> None:
        result = compute_verdict(
            _ctx(available=available, limit=limit), _product(price)
        )
        assert result.verdict is Verdict.IN_BUDGET, desc
        assert result.cash_allowed is True
        assert result.months_to_save is None
        assert result.feasible_instalment is None

    def test_reason_includes_numbers(self) -> None:
        result = compute_verdict(
            _ctx(available="500", limit="300"), _product("200")
        )
        assert "200" in result.reason
        assert "500" in result.reason
        assert "300" in result.reason


# =====================================================================
# Rule 11 — STRETCH
# =====================================================================


class TestRule11AfterPayday:
    """Sub-condition (a): passes after the next pay-day."""

    @pytest.mark.parametrize(
        "desc, available, payday, price",
        [
            ("payday fills gap", "200", "500", "600"),
            ("exactly at available+payday", "200", "500", "700"),
        ],
    )
    def test_stretch_after_payday(
        self, desc: str, available: str, payday: str, price: str
    ) -> None:
        result = compute_verdict(
            _ctx(available=available, limit=None, payday=payday),
            _product(price),
        )
        assert result.verdict is Verdict.STRETCH, desc
        assert "payment" in result.reason

    def test_payday_does_not_help_if_limit_is_the_blocker(self) -> None:
        """Price within available but exceeds limit — payday can't fix that."""
        # available=500, limit=100, payday=1000, price=200
        # within_available: True → rule 10 fails only on limit
        # after_payday: 200 <= 1500 but 200 > 100 → False
        result = compute_verdict(
            _ctx(available="500", limit="100", payday="1000", max_inst="0"),
            _product("200"),
        )
        # Should NOT be stretch-via-payday; could be stretch-via-overshoot
        # 200 <= 100*1.2=120 → False → OVER_BUDGET
        assert result.verdict is Verdict.OVER_BUDGET

    def test_payday_exceeds_but_limit_blocks(self) -> None:
        """Price exceeds available AND limit — payday covers available
        but limit still blocks → after_payday is False."""
        # available=100, limit=150, payday=500, price=200
        # after_payday: 200 <= 600 AND 200 <= 150 → False
        result = compute_verdict(
            _ctx(
                available="100", limit="150", payday="500", max_inst="0"
            ),
            _product("200"),
        )
        # small_overshoot: exceeds both.
        # available: 200 <= 100*1.2=120 → False → not stretch
        assert result.verdict is Verdict.OVER_BUDGET


class TestRule11Instalment:
    """Sub-condition (b): feasible instalment plan."""

    def test_stretch_via_instalment(self) -> None:
        ctx = _ctx(available="200", limit=None, payday="0", max_inst="150")
        plan = _inst("120", 6, "720")
        result = compute_verdict(ctx, _product("700", instalments=(plan,)))
        assert result.verdict is Verdict.STRETCH
        assert result.feasible_instalment == plan
        assert "/month" in result.reason

    def test_picks_lowest_monthly_amount(self) -> None:
        ctx = _ctx(
            available="100", limit=None, payday="0", max_inst="200"
        )
        expensive = _inst("190", 4, "760")
        cheap = _inst("100", 8, "800")
        too_high = _inst("250", 3, "750")
        result = compute_verdict(
            ctx,
            _product("700", instalments=(expensive, cheap, too_high)),
        )
        assert result.verdict is Verdict.STRETCH
        assert result.feasible_instalment == cheap

    def test_all_instalments_too_expensive(self) -> None:
        ctx = _ctx(
            available="100", limit=None, payday="0", max_inst="100"
        )
        plan = _inst("150", 6, "900")
        result = compute_verdict(
            ctx, _product("800", instalments=(plan,))
        )
        assert result.verdict is Verdict.OVER_BUDGET
        assert result.feasible_instalment is None

    def test_no_instalment_options(self) -> None:
        ctx = _ctx(
            available="100", limit=None, payday="0", max_inst="200"
        )
        result = compute_verdict(ctx, _product("800"))
        assert result.verdict is Verdict.OVER_BUDGET


class TestRule11SmallOvershoot:
    """Sub-condition (c): price within 20% overshoot tolerance."""

    @pytest.mark.parametrize(
        "desc, available, price",
        [
            ("10% over available", "500", "550"),
            ("exactly at 20% ceiling", "500", "600"),
            ("1 DT over available", "500", "501"),
        ],
    )
    def test_stretch_within_tolerance(
        self, desc: str, available: str, price: str
    ) -> None:
        ctx = _ctx(
            available=available, limit=None, payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product(price))
        assert result.verdict is Verdict.STRETCH, desc

    def test_above_tolerance_is_over_budget(self) -> None:
        """21% over available → exceeds tolerance → OVER_BUDGET."""
        ctx = _ctx(
            available="500", limit=None, payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product("605"))
        assert result.verdict is Verdict.OVER_BUDGET

    def test_overshoot_must_satisfy_both_constraints(self) -> None:
        """Price within 20% of available but > 20% of limit → OVER_BUDGET."""
        # available=500 (ceiling=600), limit=100 (ceiling=120), price=125
        ctx = _ctx(
            available="500", limit="100", payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product("125"))
        assert result.verdict is Verdict.OVER_BUDGET

    def test_overshoot_on_limit_only(self) -> None:
        """Price within available but slightly over limit → STRETCH."""
        # available=500, limit=200 (ceiling=240), price=220
        ctx = _ctx(
            available="500", limit="200", payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product("220"))
        assert result.verdict is Verdict.STRETCH

    def test_overshoot_on_available_only(self) -> None:
        """Price slightly over available but within limit → STRETCH."""
        # available=200 (ceiling=240), limit=300, price=220
        ctx = _ctx(
            available="200", limit="300", payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product("220"))
        assert result.verdict is Verdict.STRETCH


# =====================================================================
# Rule 12 — OVER_BUDGET
# =====================================================================


class TestRule12:
    """No plan works → OVER_BUDGET with months-to-save estimate."""

    def test_months_to_save_rounded_up(self) -> None:
        # available=100, price=1000, remainder=200
        # shortfall = 900 → ceil(900/200) = 5
        ctx = _ctx(
            available="100", limit=None, payday="0",
            max_inst="0", remainder="200",
        )
        result = compute_verdict(ctx, _product("1000"))
        assert result.verdict is Verdict.OVER_BUDGET
        assert result.months_to_save == 5
        assert result.cash_allowed is False

    def test_months_to_save_exact_division(self) -> None:
        # shortfall=800 / remainder=200 = 4 exactly
        ctx = _ctx(
            available="200", limit=None, payday="0",
            max_inst="0", remainder="200",
        )
        result = compute_verdict(ctx, _product("1000"))
        assert result.months_to_save == 4

    def test_impossible_to_save(self) -> None:
        """Zero monthly remainder → saving is impossible."""
        ctx = _ctx(
            available="100", limit=None, payday="0",
            max_inst="0", remainder="0",
        )
        result = compute_verdict(ctx, _product("1000"))
        assert result.verdict is Verdict.OVER_BUDGET
        assert result.months_to_save is None
        assert "not possible" in result.reason.lower()

    def test_impossible_to_save_negative_remainder(self) -> None:
        ctx = _ctx(
            available="100", limit=None, payday="0",
            max_inst="0", remainder="-50",
        )
        result = compute_verdict(ctx, _product("1000"))
        assert result.months_to_save is None

    def test_reason_includes_months(self) -> None:
        ctx = _ctx(
            available="100", limit=None, payday="0",
            max_inst="0", remainder="200",
        )
        result = compute_verdict(ctx, _product("1000"))
        assert "5 months" in result.reason


# =====================================================================
# Rule 16 — cash payment toggle
# =====================================================================


class TestRule16:
    """Cash payment is disabled when price > available (rule 16)."""

    def test_cash_allowed_for_in_budget(self) -> None:
        result = compute_verdict(
            _ctx(available="500", limit=None), _product("400")
        )
        assert result.cash_allowed is True

    def test_cash_disabled_for_stretch_above_available(self) -> None:
        """A stretch product priced above available → cash is off."""
        ctx = _ctx(available="500", limit=None, payday="1000")
        result = compute_verdict(ctx, _product("600"))
        assert result.verdict is Verdict.STRETCH
        assert result.cash_allowed is False

    def test_cash_disabled_for_over_budget(self) -> None:
        ctx = _ctx(
            available="100", limit=None, payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product("5000"))
        assert result.cash_allowed is False

    def test_cash_allowed_when_price_equals_available(self) -> None:
        result = compute_verdict(
            _ctx(available="500", limit=None), _product("500")
        )
        assert result.cash_allowed is True


# =====================================================================
# Edge cases and boundary conditions
# =====================================================================


class TestEdgeCases:
    """Boundary values, fractional amounts, and configuration."""

    def test_zero_price_always_in_budget(self) -> None:
        result = compute_verdict(
            _ctx(available="0", limit="0"), _product("0")
        )
        assert result.verdict is Verdict.IN_BUDGET

    def test_available_zero_nonzero_price_is_over_budget(self) -> None:
        """0 * 1.2 = 0, so even 1 DT has no overshoot room."""
        ctx = _ctx(
            available="0", limit=None, payday="0", max_inst="0"
        )
        result = compute_verdict(ctx, _product("1"))
        assert result.verdict is Verdict.OVER_BUDGET

    def test_custom_stretch_tolerance(self) -> None:
        """Override the default 20% tolerance to 50%."""
        ctx = _ctx(
            available="100", limit=None, payday="0", max_inst="0"
        )
        # 140 is 40% over 100 — exceeds 20% but not 50%
        result = compute_verdict(
            ctx, _product("140"), stretch_tolerance=Decimal("0.50")
        )
        assert result.verdict is Verdict.STRETCH

    def test_strict_zero_tolerance(self) -> None:
        """0% tolerance: anything above available is not a small overshoot."""
        ctx = _ctx(
            available="100", limit=None, payday="0", max_inst="0"
        )
        result = compute_verdict(
            ctx, _product("101"), stretch_tolerance=Decimal(0)
        )
        assert result.verdict is Verdict.OVER_BUDGET

    def test_fractional_amounts(self) -> None:
        """Decimals with millimes (sub-unit)."""
        ctx = _ctx(available="99.99", limit=None)
        result = compute_verdict(ctx, _product("99.99"))
        assert result.verdict is Verdict.IN_BUDGET

    def test_stretch_priority_after_payday_first(self) -> None:
        """When multiple stretch sub-conditions are true,
        the after-payday reason takes priority."""
        ctx = _ctx(
            available="400", limit=None, payday="500", max_inst="200"
        )
        plan = _inst("100", 6, "600")
        # price=480: exceeds available (400)
        # after_payday: 480 <= 400+500 → True
        # instalment: 100 <= 200 → True
        # overshoot: 480 <= 400*1.2=480 → True
        result = compute_verdict(
            ctx, _product("480", instalments=(plan,))
        )
        assert result.verdict is Verdict.STRETCH
        assert "payment" in result.reason

    def test_months_to_save_fractional_rounds_up(self) -> None:
        """ceil(901/200) = 5, not 4."""
        ctx = _ctx(
            available="99", limit=None, payday="0",
            max_inst="0", remainder="200",
        )
        result = compute_verdict(ctx, _product("1000"))
        assert result.months_to_save == 5

    def test_large_price(self) -> None:
        """Engine handles prices in the tens of thousands."""
        ctx = _ctx(
            available="500", limit=None, payday="0",
            max_inst="0", remainder="300",
        )
        result = compute_verdict(ctx, _product("50000"))
        assert result.verdict is Verdict.OVER_BUDGET
        # ceil((50000-500)/300) = ceil(165) = 165
        assert result.months_to_save == 165


# ── Monthly limit: the reason names what blocks the product ─────────


class TestMonthlyLimitReason:
    """Rules 4 and 10: the price must also fit what is left of the monthly limit."""

    def test_only_the_limit_blocks_it(self) -> None:
        ctx = _ctx(available="3120", limit="750", payday="2000")
        result = compute_verdict(ctx, ProductCandidate(price=Decimal("2749")))

        assert result.verdict == Verdict.OVER_BUDGET
        assert result.over_limit is True
        assert result.months_to_save is None  # saving changes nothing
        assert result.reason == (
            "This 2749 DT product fits your available amount (3120 DT) but is above "
            "what is left of your monthly shopping limit (750 DT)."
        )

    def test_available_and_limit_both_block_it(self) -> None:
        ctx = _ctx(available="3120", limit="750", remainder="900")
        result = compute_verdict(ctx, ProductCandidate(price=Decimal("5000")))

        assert result.over_limit is True
        assert result.months_to_save == 3
        assert result.reason == (
            "This 5000 DT product is over your budget (available: 3120 DT) and above what "
            "is left of your monthly shopping limit (750 DT). Savings needed: about 3 months."
        )

    def test_one_month_is_singular(self) -> None:
        ctx = _ctx(available="1000", limit=None, payday="0", remainder="500")
        result = compute_verdict(ctx, ProductCandidate(price=Decimal("1400")))

        assert result.reason.endswith("Savings needed: about 1 month.")
        assert result.over_limit is False

    def test_small_overshoot_of_the_limit_names_the_limit(self) -> None:
        ctx = _ctx(available="1000", limit="750", payday="0")
        result = compute_verdict(ctx, ProductCandidate(price=Decimal("900")))

        assert result.verdict == Verdict.STRETCH
        assert result.over_limit is True
        assert result.reason == (
            "This 900 DT product is slightly above what is left of your monthly "
            "shopping limit (750 DT, +20%)."
        )
