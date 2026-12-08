"""
Verdict engine — pure functions, no database, no side effects.

Business rules implemented
--------------------------
======  ==============================================================
Rule 6  Negative available → every product is **OVER_BUDGET**.
Rule 9  Each product gets a verdict + one-sentence numbered reason.
Rule 10 **IN_BUDGET** — price ≤ available AND price ≤ remaining limit.
Rule 11 **STRETCH** — fails today but:
        *(a)* passes after the next pay-day, OR
        *(b)* has an instalment plan ≤ max instalment, OR
        *(c)* price is within the small-overshoot tolerance (default 20 %).
Rule 12 **OVER_BUDGET** — no plan works (with months-to-save estimate).
Rule 16 Cash payment disabled when price > available.
Rule 20 No budget configured → no verdict (``None``).
======  ==============================================================
"""

from __future__ import annotations

import math
from decimal import Decimal

from app.core.money import format_dt

from .types import (
    Blocker,
    FinancialContext,
    InstalmentOption,
    ProductCandidate,
    StretchVia,
    Verdict,
    VerdictResult,
)

# Proposed default: 20 % above the available amount / remaining limit.
# See doc clarification for rule 11: the proposal is 20 % above the
# available amount.
STRETCH_TOLERANCE = Decimal("0.20")


# ── Public API ───────────────────────────────────────────────────────


def compute_verdict(
    ctx: FinancialContext,
    product: ProductCandidate,
    *,
    stretch_tolerance: Decimal = STRETCH_TOLERANCE,
) -> VerdictResult:
    """Compute the verdict for a single product.

    This is a **pure function**: same inputs always produce the same
    output, with no database access or side effects.

    Parameters
    ----------
    ctx:
        The user's current financial snapshot.
    product:
        The product to evaluate.
    stretch_tolerance:
        Maximum relative overshoot (0.20 = 20 %) for the "small
        overshoot" stretch sub-condition.  Override for testing or
        future configuration.
    """

    # ── Rule 20: no budget → no verdict ─────────────────────────────
    if not ctx.has_budget:
        return VerdictResult(
            verdict=None,
            reason="Complete your budget to get a verdict.",
            cash_allowed=True,
        )

    price = product.price

    # ── Rule 16: cash payment check ─────────────────────────────────
    cash_allowed = price <= ctx.available_amount

    # ── Rule 6: negative available → forced OVER_BUDGET ─────────────
    if ctx.available_amount < 0:
        return VerdictResult(
            verdict=Verdict.OVER_BUDGET,
            reason=(
                f"Your available amount is negative ({format_dt(ctx.available_amount)} DT). "
                "Every purchase is over budget."
            ),
            cash_allowed=False,
            months_to_save=_months_to_save(
                price, ctx.available_amount, ctx.monthly_remainder
            ),
            blocker=Blocker.NEGATIVE_AVAILABLE,
        )

    # ── Rule 10: IN_BUDGET ──────────────────────────────────────────
    within_available = price <= ctx.available_amount
    within_limit = (
        ctx.monthly_limit_remaining is None
        or price <= ctx.monthly_limit_remaining
    )

    if within_available and within_limit:
        limit_part = ""
        if ctx.monthly_limit_remaining is not None:
            limit_part = (
                f", remaining limit: {format_dt(ctx.monthly_limit_remaining)} DT"
            )
        return VerdictResult(
            verdict=Verdict.IN_BUDGET,
            reason=(
                f"This {format_dt(price)} DT product is within your budget "
                f"(available: {format_dt(ctx.available_amount)} DT{limit_part})."
            ),
            cash_allowed=True,
        )

    # ── Rule 11: STRETCH — three OR sub-conditions ──────────────────
    #
    # (a) Passes after next pay-day — the available amount increases,
    #     but the monthly limit must still be met because pay-day does
    #     not reset the limit.
    after_payday = (
        price <= ctx.available_amount + ctx.next_payday_amount
        and (
            ctx.monthly_limit_remaining is None
            or price <= ctx.monthly_limit_remaining
        )
    )

    # (b) Feasible instalment plan
    feasible = _best_feasible_instalment(
        product.instalment_options, ctx.max_instalment
    )

    # (c) Small overshoot of available and/or limit
    small_overshoot = _is_small_overshoot(price, ctx, stretch_tolerance)

    blocker, blocker_amount = _blocker(price, ctx)

    if after_payday or feasible is not None or small_overshoot:
        reason = _stretch_reason(
            price, ctx, after_payday, feasible, small_overshoot
        )
        return VerdictResult(
            verdict=Verdict.STRETCH,
            reason=reason,
            cash_allowed=cash_allowed,
            feasible_instalment=feasible,
            stretch_via=_stretch_via(after_payday, feasible, small_overshoot),
            over_limit=not within_limit,
            blocker=blocker,
            blocker_amount=blocker_amount,
        )

    # ── Rule 12: OVER_BUDGET ────────────────────────────────────────
    over_limit = not within_limit
    if over_limit and within_available:
        # Only the monthly limit blocks it: saving more changes nothing.
        assert ctx.monthly_limit_remaining is not None
        return VerdictResult(
            verdict=Verdict.OVER_BUDGET,
            reason=(
                f"This {format_dt(price)} DT product fits your available amount "
                f"({format_dt(ctx.available_amount)} DT) but is above what is left of "
                f"your monthly shopping limit ({format_dt(ctx.monthly_limit_remaining)} DT)."
            ),
            cash_allowed=False,
            months_to_save=None,
            over_limit=True,
            blocker=blocker,
            blocker_amount=blocker_amount,
        )
    return VerdictResult(
        verdict=Verdict.OVER_BUDGET,
        reason=_over_budget_reason(price, ctx),
        cash_allowed=False,
        months_to_save=_months_to_save(
            price, ctx.available_amount, ctx.monthly_remainder
        ),
        over_limit=over_limit,
        blocker=blocker,
        blocker_amount=blocker_amount,
    )


# ── Internal helpers ─────────────────────────────────────────────────


def _blocker(price: Decimal, ctx: FinancialContext) -> tuple[Blocker, Decimal | None]:
    """What keeps *price* from fitting (only called when it is not IN_BUDGET)."""
    if ctx.available_amount < 0:
        return Blocker.NEGATIVE_AVAILABLE, None
    over_available = price > ctx.available_amount
    left = ctx.monthly_limit_remaining
    over_limit = left is not None and price > left
    if over_available and over_limit:
        return Blocker.AVAILABLE_AND_LIMIT, price - ctx.available_amount
    if over_available:
        return Blocker.AVAILABLE, price - ctx.available_amount
    assert left is not None  # not IN_BUDGET, so the limit is what blocks
    if left <= 0:
        return Blocker.LIMIT_REACHED, None
    return Blocker.MONTHLY_LIMIT, left


def blocker_text(blocker: Blocker, amount: Decimal | None) -> str:
    """Short card line (numbers included)."""
    match blocker:
        case Blocker.MONTHLY_LIMIT:
            return f"Above your monthly limit ({format_dt(amount)} DT left)"
        case Blocker.LIMIT_REACHED:
            return "Monthly limit reached for this month"
        case Blocker.AVAILABLE:
            return f"More than you can spend now (needs {format_dt(amount)} DT more)"
        case Blocker.AVAILABLE_AND_LIMIT:
            return f"Needs {format_dt(amount)} DT more, and above your monthly limit"
        case Blocker.NEGATIVE_AVAILABLE:
            return "Your savings and instalments use all your money"


def _best_feasible_instalment(
    options: tuple[InstalmentOption, ...],
    max_instalment: Decimal,
) -> InstalmentOption | None:
    """Return the feasible instalment with the lowest monthly amount."""
    feasible = [opt for opt in options if opt.monthly_amount <= max_instalment]
    if not feasible:
        return None
    return min(feasible, key=lambda o: o.monthly_amount)


def _is_small_overshoot(
    price: Decimal,
    ctx: FinancialContext,
    tolerance: Decimal,
) -> bool:
    """True when the price exceeds available / limit by ≤ *tolerance*.

    Both exceeded constraints must be within the tolerance band for the
    overshoot to qualify.  If neither constraint is exceeded the product
    would already be IN_BUDGET, so we return ``False``.
    """
    exceeds_available = price > ctx.available_amount
    exceeds_limit = (
        ctx.monthly_limit_remaining is not None
        and price > ctx.monthly_limit_remaining
    )

    if not exceeds_available and not exceeds_limit:
        return False  # nothing is exceeded — should have been IN_BUDGET

    if exceeds_available:
        ceiling = ctx.available_amount * (1 + tolerance)
        if price > ceiling:
            return False

    if exceeds_limit:
        assert ctx.monthly_limit_remaining is not None  # for type checker
        ceiling = ctx.monthly_limit_remaining * (1 + tolerance)
        if price > ceiling:
            return False

    return True


def _months_to_save(
    price: Decimal,
    available: Decimal,
    monthly_remainder: Decimal,
) -> int | None:
    """Estimate the months of saving needed to afford *price*.

    Returns ``None`` when saving is impossible (non-positive monthly
    remainder).  Returns ``0`` when the product is already affordable.
    """
    shortfall = price - available
    if shortfall <= 0:
        return 0
    if monthly_remainder <= 0:
        return None
    return math.ceil(shortfall / monthly_remainder)


def _stretch_via(
    after_payday: bool,
    feasible: InstalmentOption | None,
    small_overshoot: bool,
) -> StretchVia | None:
    """Which sub-condition of rule 11 applies (same priority as the reason)."""
    if after_payday:
        return StretchVia.PAYDAY
    if feasible is not None:
        return StretchVia.INSTALMENT
    if small_overshoot:
        return StretchVia.OVERSHOOT
    return None


def _stretch_reason(
    price: Decimal,
    ctx: FinancialContext,
    after_payday: bool,
    feasible: InstalmentOption | None,
    small_overshoot: bool,
) -> str:
    """Build a one-sentence English reason for a STRETCH verdict (rule 9).

    When several sub-conditions are true, the priority is:
    after-payday > instalment > small overshoot.
    """
    if after_payday:
        return (
            f"This {format_dt(price)} DT product is above your available amount "
            f"({format_dt(ctx.available_amount)} DT) but fits after your next "
            f"payment of {format_dt(ctx.next_payday_amount)} DT."
        )

    if feasible is not None:
        return (
            f"This {format_dt(price)} DT product is payable in "
            f"{feasible.num_months} x {format_dt(feasible.monthly_amount)} DT/month "
            f"(max instalment: {format_dt(ctx.max_instalment)} DT)."
        )

    if small_overshoot and price <= ctx.available_amount:
        # Only the monthly limit is exceeded (rule 11c applies to it too).
        assert ctx.monthly_limit_remaining is not None
        limit = ctx.monthly_limit_remaining
        pct = ((price - limit) / limit * 100).quantize(Decimal(1)) if limit > 0 else Decimal(0)
        return (
            f"This {format_dt(price)} DT product is slightly above what is left of your "
            f"monthly shopping limit ({format_dt(limit)} DT, +{pct}%)."
        )

    if small_overshoot:
        if ctx.available_amount > 0:
            pct = (
                (price - ctx.available_amount)
                / ctx.available_amount
                * 100
            ).quantize(Decimal(1))
        else:
            pct = Decimal(0)
        return (
            f"This {format_dt(price)} DT product is slightly above your "
            f"available amount ({format_dt(ctx.available_amount)} DT, +{pct}%)."
        )

    # Fallback — should not happen if the caller checked the conditions.
    return f"This {format_dt(price)} DT product is a stretch."


def _over_budget_reason(price: Decimal, ctx: FinancialContext) -> str:
    """Build a one-sentence English reason for OVER_BUDGET (rules 9+12)."""
    months = _months_to_save(
        price, ctx.available_amount, ctx.monthly_remainder
    )
    base = (
        f"This {format_dt(price)} DT product is over your budget "
        f"(available: {format_dt(ctx.available_amount)} DT)."
    )
    if ctx.monthly_limit_remaining is not None and price > ctx.monthly_limit_remaining:
        base = (
            f"{base[:-1]} and above what is left of your monthly shopping limit "
            f"({format_dt(ctx.monthly_limit_remaining)} DT)."
        )
    if months is not None and months > 0:
        unit = "month" if months == 1 else "months"
        return f"{base} Savings needed: about {months} {unit}."
    if months is None:
        return f"{base} Saving is not possible with your current monthly remainder."
    return base
