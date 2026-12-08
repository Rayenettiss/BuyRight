"""Pure-function financial calculations (no database, no I/O).

These implement the core business rules for M4-03:
  Rule 1 — monthly_remainder = incomes − fixed_expenses − instalments
  Rule 2 — available = wallet_balance − savings − instalments the wallet still owes
           in the current pay cycle (0 once the salary of the cycle is deposited:
           the salary already left them out, see ``services/payday.py``)
  Rule 6 — if available < 0, every product is "over budget"
  Rule 7 — deprecated: the payday deposit is the rule 1 remainder, so it can never
           exceed it
  Rule 8 — variable income → min of monthly_history (or the declared amount)
"""

from __future__ import annotations

import calendar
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
    start_date: date | None = None  # first month of the instalment
    months_count: int | None = None  # how many monthly debits in total


@dataclass(frozen=True)
class BudgetData:
    wallet_balance: Decimal = ZERO
    payday_day: int | None = None
    savings: Decimal = ZERO
    monthly_purchase_limit: Decimal | None = None
    max_instalment: Decimal | None = None
    # True when this pay cycle's salary is already in the wallet (rule 2 then reserves
    # nothing: the salary was paid out net of the instalments).
    salary_received: bool = False
    # Debits before this day were never owed by the wallet (the budget did not exist).
    owed_since: date | None = None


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


def on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def add_months(year: int, month: int, months: int) -> tuple[int, int]:
    index = year * 12 + (month - 1) + months
    return index // 12, index % 12 + 1


def pay_cycle(payday_day: int, today: date) -> tuple[date, date]:
    """The pay cycle containing *today*: ``(last payday, next payday)``.

    A payday that falls on *today* has been received, so it starts the cycle.
    Short months clamp the day (payday 31 → 28 February).
    """
    this_month = on_day(today.year, today.month, payday_day)
    if this_month <= today:
        year, month = add_months(today.year, today.month, 1)
        return this_month, on_day(year, month, payday_day)
    year, month = add_months(today.year, today.month, -1)
    return on_day(year, month, payday_day), this_month


def debit_dates(inst: InstalmentData, start: date, end: date) -> list[date]:
    """Debit dates of *inst* with ``start <= date < end``.

    The debit day is clamped to short months. A date counts when it is not before
    the instalment's ``start_date`` and fewer than ``months_count`` months have
    elapsed since it. Without a ``start_date`` the instalment simply counts while
    ``months_remaining`` is positive.
    """
    if inst.start_date is None or inst.months_count is None:
        if inst.months_remaining <= 0:
            return []
    dates: list[date] = []
    year, month = start.year, start.month
    while date(year, month, 1) < end:
        d = on_day(year, month, inst.debit_day)
        if start <= d < end:
            if inst.start_date is None or inst.months_count is None:
                dates.append(d)
            else:
                elapsed = (d.year - inst.start_date.year) * 12 + (d.month - inst.start_date.month)
                if d >= inst.start_date and elapsed < inst.months_count:
                    dates.append(d)
        year, month = add_months(year, month, 1)
    return dates


def instalments_before_next_payday(
    instalments: list[InstalmentData],
    today: date,
    payday_day: int | None,
    *,
    salary_received: bool = False,
    owed_since: date | None = None,
) -> Decimal:
    """Rule 2 helper: instalment debits the wallet still owes in this pay cycle.

    Without a payday: debits from today to the end of the month (legacy). With one:
    0 once this cycle's salary is deposited, otherwise every debit dated in
    ``[max(cycle start, owed_since), next payday)``, past days included, because the
    wallet never paid them. ``owed_since=None`` means "from today".
    """
    if payday_day is None:
        # No payday configured → count debits from today to end of month
        legacy = [
            inst.monthly_amount
            for inst in instalments
            if inst.months_remaining > 0 and inst.debit_day >= today.day
        ]
        return sum(legacy, ZERO)

    if salary_received:
        return ZERO
    cycle_start, cycle_end = pay_cycle(payday_day, today)
    start = max(cycle_start, owed_since or today)
    return sum(
        (
            inst.monthly_amount * len(debit_dates(inst, start, cycle_end))
            for inst in instalments
        ),
        ZERO,
    )


def available_to_spend(
    budget: BudgetData,
    instalments: list[InstalmentData],
    today: date,
) -> Decimal:
    """Rule 2: available = wallet_balance − savings − instalments still owed this cycle."""
    due = instalments_before_next_payday(
        instalments,
        today,
        budget.payday_day,
        salary_received=budget.salary_received,
        owed_since=budget.owed_since,
    )
    return budget.wallet_balance - budget.savings - due


def is_negative_available(available: Decimal) -> bool:
    """Rule 6: when available < 0 every product is 'over budget'."""
    return available < ZERO


def payday_deposit_amount(remainder: Decimal) -> Decimal:
    """What a salary day adds to the wallet: the rule 1 remainder, never below 0."""
    return max(remainder, ZERO)
