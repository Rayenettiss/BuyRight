"""When the user can afford a product, and what paying it in instalments looks like.

Computed by rules from the user's money (the verdict never changes here; the
advice facts are untouched). Pure functions: no database access, except the small
:func:`for_user` helper that reads the user's budget and wallet.

Affordable from (rules 1, 2, 4, 10, 11 (a), 12)
  Assumes the user spends nothing else from now on. The first day among
  today, every payday (rule 1 remainder arrives on ``payday_day``) and the 1st
  of every following month (the monthly limit starts again) on which

    price <= money available            (rule 2 + the paydays so far)
    price <= monthly limit left         (rule 4; a % limit is taken from the
                                         projected money, like the verdict)

  Table of results:

    code            when
    now             rule 10: it fits today
    payday          rule 11 (a): it fits after the next payday
    saving          rule 12: it fits after k paydays (k = months to save)
    limit_reset     only the monthly limit blocks it: the 1st of next month(s)
    limit_too_low   even with the limit unused it is above the limit
    cannot_save     nothing is left each month (or more than 10 years)
    no_payday       no salary day is set, so no saving date can be computed
  No budget gives no answer (rule 20). Horizon: 120 months.

Instalment simulation (doc 05)
  3, 6 and 12 equal monthly payments (rounded up to the dinar, as in the
  advice), the first today. Each plan is checked against the largest instalment
  the user accepts (entered by the user, no default), the money available now,
  the monthly limit month by month (an instalment counts against the limit only
  in the month it is paid, never the total) and the monthly remainder (later
  payments come out of it). A simulation: the shop must offer the plan.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from app.core.money import format_dt
from app.models.user import User
from app.services.advice import instalment_plans
from app.services.financial import (
    add_months,
    effective_monthly_limit,
    on_day,
    pay_cycle,
    percent_limit_base,
)
from app.services.products import RatedProduct, build_financial_context
from app.services.wallet import monthly_purchase_used
from app.verdict.types import FinancialContext, Verdict

ZERO = Decimal("0")
MAX_MONTHS = 120


@dataclass(frozen=True)
class LimitSettings:
    mode: str | None  # LimitMode value (same reading as effective_monthly_limit)
    fixed: Decimal | None  # Budget.monthly_purchase_limit
    percent: Decimal | None  # Budget.monthly_limit_percent
    used_this_month: Decimal  # purchases already counted against the limit this month

    def limit(self, available: Decimal, used: Decimal) -> Decimal | None:
        return effective_monthly_limit(
            self.mode, self.fixed, self.percent, percent_limit_base(available, used)
        )


class AffordableCode(StrEnum):
    NOW = "now"
    PAYDAY = "payday"
    SAVING = "saving"
    LIMIT_RESET = "limit_reset"
    LIMIT_TOO_LOW = "limit_too_low"
    CANNOT_SAVE = "cannot_save"
    NO_PAYDAY = "no_payday"


@dataclass(frozen=True)
class Affordability:
    code: AffordableCode
    on: date | None
    months: int | None  # paydays to wait (0: now)
    text: str


def _long(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def affordable_from(
    price: Decimal,
    ctx: FinancialContext,
    limit: LimitSettings,
    payday_day: int | None,
    today: date,
) -> Affordability | None:
    """The first day the product fits the money and the monthly limit (see module doc)."""
    if not ctx.has_budget:
        return None

    deposit = ctx.next_payday_amount
    paydays: list[date] = []
    if payday_day and deposit > 0:
        first = pay_cycle(payday_day, today)[1]
        for k in range(MAX_MONTHS):
            year, month = add_months(first.year, first.month, k)
            paydays.append(on_day(year, month, payday_day))

    has_limit = limit.limit(ctx.available_amount, limit.used_this_month) is not None
    resets: list[date] = []
    if has_limit:
        for k in range(1, MAX_MONTHS + 1):
            year, month = add_months(today.year, today.month, k)
            resets.append(date(year, month, 1))

    candidates = sorted({today, *paydays, *resets})
    payday_set = set(paydays)
    for day in candidates:
        waited = bisect_right(paydays, day)
        available = ctx.available_amount + waited * deposit
        used = limit.used_this_month if (day.year, day.month) == (today.year, today.month) else ZERO
        cap = limit.limit(available, used)
        if price > available or (cap is not None and price > cap - used):
            continue
        if day == today:
            return Affordability(AffordableCode.NOW, day, 0, "You can buy it today.")
        if day in payday_set:
            if waited == 1:
                text = f"Affordable from your payday on {_long(day)}."
                return Affordability(AffordableCode.PAYDAY, day, 1, text)
            text = f"Affordable from {_long(day)}, after {waited} paydays of saving."
            return Affordability(AffordableCode.SAVING, day, waited, text)
        text = f"Affordable from {_long(day)}, when your monthly limit starts again."
        return Affordability(AffordableCode.LIMIT_RESET, day, waited, text)

    horizon_money = ctx.available_amount + len(paydays) * deposit
    cap = limit.limit(horizon_money, ZERO)
    if cap is not None and price > cap:
        return Affordability(
            AffordableCode.LIMIT_TOO_LOW,
            None,
            None,
            f"It is above your monthly shopping limit ({format_dt(cap)} DT): "
            "raise the limit to buy it.",
        )
    if not payday_day:
        return Affordability(
            AffordableCode.NO_PAYDAY,
            None,
            None,
            "Set your salary day to see when you can afford it.",
        )
    return Affordability(
        AffordableCode.CANNOT_SAVE,
        None,
        None,
        "Nothing is left each month to save for it with your current budget.",
    )


@dataclass(frozen=True)
class InstalmentSimulation:
    months: int
    monthly_amount: Decimal
    total: Decimal
    first_payment_on: date
    last_payment_on: date
    within_max_instalment: bool
    within_available: bool
    within_monthly_limit: bool
    within_remainder: bool
    fits: bool
    blocked_by: str | None  # max_instalment_not_set | max_instalment | available | monthly_limit | remainder
    text: str


_REASONS = {
    "max_instalment_not_set": "set your largest accepted instalment in Settings",
    "available": "more than you can spend now",
    "monthly_limit": "above what is left of your monthly limit",
    "remainder": "more than what is left each month",
}


def simulate_instalments(
    price: Decimal,
    ctx: FinancialContext,
    limit: LimitSettings,
    max_instalment: Decimal | None,
    verdict: Verdict | None,
    instalments_enabled: bool,
    today: date,
) -> list[InstalmentSimulation]:
    """3, 6 and 12 monthly payments checked against the user's rules (see module doc)."""
    if (
        not ctx.has_budget
        or verdict in (None, Verdict.IN_BUDGET)
        or not instalments_enabled
    ):
        return []

    has_max = max_instalment is not None and max_instalment > 0
    later_cap = limit.limit(ctx.available_amount, ZERO)  # a later month starts unused
    simulations = []
    for months, monthly, _ in instalment_plans(price, max_instalment or ZERO):
        year, month = add_months(today.year, today.month, months - 1)
        last = on_day(year, month, today.day)
        within_max = has_max and monthly <= max_instalment
        within_available = monthly <= ctx.available_amount
        within_limit = (
            ctx.monthly_limit_remaining is None
            or (monthly <= ctx.monthly_limit_remaining and (later_cap is None or monthly <= later_cap))
        )
        within_remainder = monthly <= ctx.monthly_remainder
        if not has_max:
            blocked = "max_instalment_not_set"
        elif not within_max:
            blocked = "max_instalment"
        elif not within_available:
            blocked = "available"
        elif not within_limit:
            blocked = "monthly_limit"
        elif not within_remainder:
            blocked = "remainder"
        else:
            blocked = None
        text = (
            f"{months} × {format_dt(monthly)} DT a month, {format_dt(monthly * months)} DT "
            f"in total, last payment {_long(last)}"
        )
        if blocked == "max_instalment":
            text += f"; above your largest accepted instalment ({format_dt(max_instalment)} DT)."
        elif blocked:
            text += f"; {_REASONS[blocked]}."
        else:
            text += "."
        simulations.append(
            InstalmentSimulation(
                months=months,
                monthly_amount=monthly,
                total=monthly * months,
                first_payment_on=today,
                last_payment_on=last,
                within_max_instalment=within_max,
                within_available=within_available,
                within_monthly_limit=within_limit,
                within_remainder=within_remainder,
                fits=blocked is None,
                blocked_by=blocked,
                text=text,
            )
        )
    return simulations


def for_user(
    user: User, item: RatedProduct, today: date
) -> tuple[Affordability | None, list[InstalmentSimulation]]:
    """Both answers for one product of the user (the same snapshot the verdict used)."""
    budget = user.budget
    if budget is None or item.best_offer is None:
        return None, []
    ctx = build_financial_context(user, today)
    if not ctx.has_budget:
        return None, []
    limit = LimitSettings(
        budget.monthly_limit_mode,
        budget.monthly_purchase_limit,
        budget.monthly_limit_percent,
        monthly_purchase_used(getattr(user, "wallet_transactions", ()) or (), today),
    )
    price = item.best_offer.price
    return (
        affordable_from(price, ctx, limit, budget.payday_day, today),
        simulate_instalments(
            price,
            ctx,
            limit,
            budget.max_instalment,
            item.result.verdict,
            "instalments" in (budget.payment_methods or []),
            today,
        ),
    )
