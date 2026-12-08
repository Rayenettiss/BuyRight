"""Pure-function financial calculations (no database, no I/O).

These implement the core business rules for M4-03:
  Rule 1 — monthly_remainder = incomes − fixed_expenses − instalments
  Rule 2 — available = wallet_balance − savings − instalments_before_next_payday
  Rule 6 — if available < 0, every product is "over budget"
  Rule 7 — warning when payday_amount > monthly_remainder
  Rule 8 — variable income → min of monthly_history (or the declared amount)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum

ZERO = Decimal("0")


# ── Lightweight value objects (no ORM dependency) ─────────────────────

@dataclass(frozen=True)
class IncomeData:
    amount: Decimal
    is_variable: bool = False
    monthly_history: list[Decimal] = field(default_factory=list)

    @property
    def effective(self) -> Decimal:
        """Rule 8: for variable income use the lowest of the recent months."""
        if self.is_variable and self.monthly_history:
            return min(self.monthly_history)
        return self.amount


@dataclass(frozen=True)
class InstalmentData:
    monthly_amount: Decimal
    debit_day: int
    months_remaining: int          # already computed by the model


@dataclass(frozen=True)
class BudgetData:
    wallet_balance: Decimal = ZERO
    payday_amount: Decimal | None = None
    payday_day: int | None = None
    savings: Decimal = ZERO
    monthly_purchase_limit: Decimal | None = None
    max_instalment: Decimal | None = None


class LimitMode(StrEnum):
    """How the monthly shopping limit (rule 4) is set."""

    OFF = "off"  # no monthly limit (the amount and percentage are kept for later)
    FIXED = "fixed"  # the amount the user typed
    PERCENT = "percent"  # a share of the money available to spend (rule 2)


def effective_monthly_limit(
    mode: str | None,
    fixed_amount: Decimal | None,
    percent: Decimal | None,
    base: Decimal,
) -> Decimal | None:
    """The monthly shopping limit in DT, or None when there is none.

    In percent mode it is ``percent`` % of ``base`` (see ``percent_limit_base``:
    the money available to spend, rule 2, plus the purchases already counted this
    month), rounded down to the dinar, never below 0. It changes as soon as the
    wallet, the savings or the instalments change.
    """
    if mode == LimitMode.OFF:
        return None
    if mode == LimitMode.PERCENT and percent is not None:
        share = max(base, ZERO) * percent / 100
        return share.quantize(Decimal("1"), rounding=ROUND_DOWN)
    return fixed_amount


def percent_limit_base(available: Decimal, used: Decimal) -> Decimal:
    """What a % limit is taken from: the money available to spend (rule 2) plus the
    purchases already counted against the limit this month. A purchase leaves the
    wallet AND counts in `used`; adding it back keeps the limit steady, so it is
    counted once (in `used`), not twice."""
    return available + used


class SpendReason(StrEnum):
    """Why "you can spend now" has its value (the header explains it)."""

    AVAILABLE = "available"  # the money available decides (no limit, or limit not tighter)
    MONTHLY_LIMIT = "monthly_limit"  # what is left of the monthly limit is smaller
    LIMIT_REACHED = "limit_reached"  # the monthly limit is used up until next month
    NO_REMAINDER = "no_remainder"  # value kept for API compat: only reached when the % limit rounds to 0 DT (too little money available)
    NEGATIVE_AVAILABLE = "negative_available"  # rule 6: savings and instalments take it all


@dataclass(frozen=True)
class SpendingPower:
    amount: Decimal  # never below 0
    reason: SpendReason
    limit_resets_on: date | None  # first day of next month, when a limit applies


def spending_power(
    available: Decimal,
    limit: Decimal | None,
    used: Decimal,
    mode: str | None,
    today: date,
) -> SpendingPower:
    """What one purchase can cost today and still fit the budget (rules 2, 4, 10).

    The same rule as the verdict: the price must fit both the money available
    and what is left of the monthly limit, so the header and the badges agree.
    """
    resets_on = (
        date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        if limit is not None
        else None
    )
    if available <= ZERO:
        return SpendingPower(ZERO, SpendReason.NEGATIVE_AVAILABLE, resets_on)
    if limit is None:
        return SpendingPower(available, SpendReason.AVAILABLE, None)
    remaining = limit - used
    # A % limit of 0 DT means too little money available for the share to reach 1 DT.
    if mode == LimitMode.PERCENT and limit <= ZERO:
        return SpendingPower(ZERO, SpendReason.NO_REMAINDER, resets_on)
    if remaining <= ZERO:
        return SpendingPower(ZERO, SpendReason.LIMIT_REACHED, resets_on)
    if remaining < available:
        return SpendingPower(remaining, SpendReason.MONTHLY_LIMIT, resets_on)
    return SpendingPower(available, SpendReason.AVAILABLE, resets_on)


# ── Calculations ──────────────────────────────────────────────────────

def total_income(incomes: list[IncomeData]) -> Decimal:
    return sum((i.effective for i in incomes), ZERO)


def total_fixed_expenses(amounts: list[Decimal]) -> Decimal:
    return sum(amounts, ZERO)


def total_instalment_payments(instalments: list[InstalmentData]) -> Decimal:
    """Sum of all running instalment monthly amounts."""
    return sum(
        (inst.monthly_amount for inst in instalments if inst.months_remaining > 0),
        ZERO,
    )


def monthly_remainder(
    incomes: list[IncomeData],
    expense_amounts: list[Decimal],
    instalments: list[InstalmentData],
) -> Decimal:
    """Rule 1: what remains after every fixed obligation."""
    return (
        total_income(incomes)
        - total_fixed_expenses(expense_amounts)
        - total_instalment_payments(instalments)
    )


def instalments_before_next_payday(
    instalments: list[InstalmentData],
    today: date,
    payday_day: int | None,
) -> Decimal:
    """Rule 2 helper: sum of instalment debits due between *today* and
    the next payday (exclusive).  If there is no payday, assume end-of-month."""
    if payday_day is None:
        # No payday configured → count debits from today to end of month
        due = [
            inst.monthly_amount
            for inst in instalments
            if inst.months_remaining > 0 and inst.debit_day >= today.day
        ]
        return sum(due, ZERO)

    due: list[Decimal] = []
    for inst in instalments:
        if inst.months_remaining <= 0:
            continue
        # Wrap-around: today is day 20, payday is day 5 → range [20..31] + [1..4]
        if today.day < payday_day:
            if today.day <= inst.debit_day < payday_day:
                due.append(inst.monthly_amount)
        else:
            # payday already passed or is today → next payday is next month
            if inst.debit_day >= today.day or inst.debit_day < payday_day:
                due.append(inst.monthly_amount)
    return sum(due, ZERO)


def available_to_spend(
    budget: BudgetData,
    instalments: list[InstalmentData],
    today: date,
) -> Decimal:
    """Rule 2: available = wallet_balance − savings − instalments_before_next_payday."""
    due = instalments_before_next_payday(instalments, today, budget.payday_day)
    return budget.wallet_balance - budget.savings - due


def is_negative_available(available: Decimal) -> bool:
    """Rule 6: when available < 0 every product is 'over budget'."""
    return available < ZERO


def payday_exceeds_remainder(
    payday_amount: Decimal | None,
    remainder: Decimal,
) -> bool:
    """Rule 7: warn when the payday deposit is higher than what's left after
    subtracting all obligations."""
    if payday_amount is None:
        return False
    return payday_amount > remainder
