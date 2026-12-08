"""
Domain types for the verdict engine.

All monetary values use ``Decimal`` to avoid floating-point rounding errors
in financial calculations.  The types here are plain frozen dataclasses with
no database or framework dependency so they can be imported everywhere.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

# ── Verdict enum ─────────────────────────────────────────────────────


class Verdict(StrEnum):
    """The three possible verdicts for a product (rules 10-12).

    Values are lower-case English identifiers used in the API; the
    user-facing French labels are produced by :func:`verdict_label`.
    """

    IN_BUDGET = "in_budget"  # Dans votre budget
    STRETCH = "stretch"  # Un effort
    OVER_BUDGET = "over_budget"  # Hors budget


class StretchVia(StrEnum):
    """Which sub-condition of rule 11 made a product a STRETCH.

    When several apply, the priority is payday > instalment > overshoot (the
    same order as the one-sentence reason).
    """

    PAYDAY = "payday"  # rule 11 (a): affordable after the next pay-day
    INSTALMENT = "instalment"  # rule 11 (b): a plan under the max instalment
    OVERSHOOT = "overshoot"  # rule 11 (c): small overshoot of the available amount


class Blocker(StrEnum):
    """What keeps a product from "Fits your budget" (rules 2, 4, 6, 10), shown on the card."""

    MONTHLY_LIMIT = "monthly_limit"  # only the limit left is below the price
    LIMIT_REACHED = "limit_reached"  # the limit left is 0 or less
    AVAILABLE = "available"  # only the money available (rule 2) is short
    AVAILABLE_AND_LIMIT = "available_and_limit"
    NEGATIVE_AVAILABLE = "negative_available"  # rule 6


#: French labels shown to the user.
VERDICT_LABELS: dict[Verdict, str] = {
    Verdict.IN_BUDGET: "Dans votre budget",
    Verdict.STRETCH: "Un effort",
    Verdict.OVER_BUDGET: "Hors budget",
}


def verdict_label(v: Verdict) -> str:
    """Return the user-facing French label for a verdict."""
    return VERDICT_LABELS[v]


# ── Instalment plans ────────────────────────────────────────────────


@dataclass(frozen=True)
class InstalmentOption:
    """One instalment plan offered by a shop for a product."""

    monthly_amount: Decimal  # amount due each month
    num_months: int  # plan duration
    total: Decimal  # total cost over the plan's lifetime


# ── Financial context (engine input) ────────────────────────────────


@dataclass(frozen=True)
class FinancialContext:
    """Snapshot of the user's financial state.

    Pre-computed from wallet and budget data by the calling layer.
    The verdict engine treats this as a read-only input.

    Attributes:
        has_budget: ``False`` when the user has not configured any budget
            yet → products are shown without a verdict (rule 20).
        available_amount: Rule 2 — ``wallet − savings − upcoming
            instalments before the next pay-day``.
        monthly_limit_remaining: Rule 4 — ``monthly limit − purchases
            already made this month`` (a % limit is taken from the money
            available plus those purchases, so they are counted once).  ``None`` when the user has not
            set a monthly spending limit.
        next_payday_amount: Amount arriving on the next pay-day.  ``0``
            if no pay-day is configured.
        max_instalment: Maximum monthly instalment the user accepts.
        monthly_remainder: Rule 1 — ``income + other income − fixed
            expenses − instalment obligations``.  Used to estimate the
            number of months needed to save for an over-budget product.
    """

    has_budget: bool
    available_amount: Decimal
    monthly_limit_remaining: Decimal | None
    next_payday_amount: Decimal
    max_instalment: Decimal
    monthly_remainder: Decimal


# ── Product candidate (engine input) ────────────────────────────────


@dataclass(frozen=True)
class ProductCandidate:
    """A product to evaluate against the user's financial context."""

    price: Decimal
    instalment_options: tuple[InstalmentOption, ...] = ()


# ── Verdict result (engine output) ──────────────────────────────────


@dataclass(frozen=True)
class VerdictResult:
    """The verdict engine's output for one product.

    Attributes:
        verdict: The verdict, or ``None`` when the user has no budget
            configured (rule 20).
        reason: One-sentence explanation with numbers (rule 9).
        cash_allowed: Whether a cash payment is feasible for this
            product (rule 16 — disabled when price > available).
        months_to_save: For ``OVER_BUDGET``, how many months of saving
            are needed to afford the product (rule 12).  ``None`` when
            saving is impossible (non-positive monthly remainder).
        feasible_instalment: The best fitting instalment option among
            those under *max_instalment*, if any (rule 11-b).
        stretch_via: For ``STRETCH``, the sub-condition that applies
            (priority payday > instalment > overshoot); ``None`` otherwise.
        over_limit: The price is above what is left of the monthly shopping
            limit (rules 4 and 10). When it is the only blocker, saving does
            not help: ``months_to_save`` is ``None``.
        blocker: What keeps the product from fitting (rules 2, 4, 6, 10);
            ``None`` for ``IN_BUDGET`` and when there is no budget (rule 20).
        blocker_amount: Limit left for ``MONTHLY_LIMIT``; shortfall
            ``price - available`` for ``AVAILABLE`` / ``AVAILABLE_AND_LIMIT``.
    """

    verdict: Verdict | None
    reason: str
    cash_allowed: bool
    months_to_save: int | None = None
    feasible_instalment: InstalmentOption | None = None
    stretch_via: StretchVia | None = None
    over_limit: bool = False
    blocker: Blocker | None = None
    blocker_amount: Decimal | None = None
