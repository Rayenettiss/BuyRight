"""Financial-profile router (M4-03).

PUT  /api/v1/me/financial-profile
GET  /api/v1/me/financial-summary
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.profile import Income
from app.models.user import User
from app.schemas.financial import (
    BudgetOut,
    FinancialProfileIn,
    FinancialProfileOut,
    FinancialSummaryOut,
    FixedExpenseOut,
    IncomeOut,
    InstalmentOut,
)
from app.services import payday as payday_service
from app.services.financial import (
    BudgetData,
    IncomeData,
    LimitMode,
    available_to_spend,
    effective_monthly_limit,
    instalments_before_next_payday,
    is_negative_available,
    monthly_remainder,
    pay_cycle,
    payday_deposit_amount,
    percent_limit_base,
    spending_power,
    total_fixed_expenses,
    total_income,
    total_instalment_payments,
)
from app.services.financial_profile import apply_financial_profile
from app.services.onboarding import budget_is_set
from app.services.wallet import monthly_purchase_used

router = APIRouter(prefix="/api/v1/me", tags=["financial-profile"])

ZERO = Decimal("0")


# ── PUT /me/financial-profile ─────────────────────────────────────────


@router.put("/financial-profile", response_model=FinancialProfileOut)
def upsert_financial_profile(
    body: FinancialProfileIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FinancialProfileOut:
    """Create or replace the user's full financial profile.

    Each section (incomes, expenses, instalments, budget) is replaced
    atomically when present in the payload.  Omitted sections are left
    unchanged — this lets the onboarding wizard save one step at a time.
    """
    today = date.today()
    apply_financial_profile(db, user, body)
    return _profile_response(user, today)


# ── GET /me/financial-summary ─────────────────────────────────────────


@router.get("/financial-summary", response_model=FinancialSummaryOut)
def get_financial_summary(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FinancialSummaryOut:
    """Return the monthly remainder and the available amount.

    Rules 1, 2, 6, 8. The salary of the month is added to the wallet first when it
    is due and not yet deposited (idempotent catch-up; missed months are not
    caught up), so the numbers below already include it.
    """
    payday_service.apply_payday_deposit(db, user)
    return build_financial_summary(user, date.today())


def build_financial_summary(user: User, today: date | None = None) -> FinancialSummaryOut:
    """Compute FinancialSummaryOut for *user* on *today*."""
    today = today or date.today()

    income_data = [
        IncomeData(
            amount=i.amount,
            is_variable=i.is_variable,
            monthly_history=[Decimal(str(v)) for v in i.monthly_history]
            if i.monthly_history
            else [],
        )
        for i in user.incomes
    ]
    expense_amounts = [e.amount for e in user.fixed_expenses]
    instalment_data = [
        payday_service.instalment_data(inst, today) for inst in user.instalments
    ]

    budget = user.budget
    budget_data = BudgetData(
        wallet_balance=budget.starting_balance if budget else ZERO,
        payday_day=budget.payday_day if budget else None,
        savings=budget.savings if budget else ZERO,
        monthly_purchase_limit=budget.monthly_purchase_limit if budget else None,
        max_instalment=budget.max_instalment if budget else None,
        salary_received=payday_service.salary_received_this_cycle(user, today),
        owed_since=payday_service.owed_since(budget),
    )

    inc_total = total_income(income_data)
    exp_total = total_fixed_expenses(expense_amounts)
    inst_total = total_instalment_payments(instalment_data)
    remainder = monthly_remainder(income_data, expense_amounts, instalment_data)
    avail = available_to_spend(budget_data, instalment_data, today)

    # Recompute the component so the response is transparent
    inst_before_payday = instalments_before_next_payday(
        instalment_data,
        today,
        budget_data.payday_day,
        salary_received=budget_data.salary_received,
        owed_since=budget_data.owed_since,
    )
    next_payday = (
        pay_cycle(budget_data.payday_day, today)[1] if budget_data.payday_day else None
    )

    used = monthly_purchase_used(getattr(user, "wallet_transactions", ()) or (), today)
    limit = (
        effective_monthly_limit(
            budget.monthly_limit_mode,
            budget.monthly_purchase_limit,
            budget.monthly_limit_percent,
            percent_limit_base(avail, used),
        )
        if budget
        else None
    )
    remaining = (limit - used) if limit is not None else None
    power = spending_power(
        avail, limit, used, budget.monthly_limit_mode if budget else None, today
    )

    return FinancialSummaryOut(
        total_incomes=inc_total,
        total_fixed_expenses=exp_total,
        total_instalments=inst_total,
        monthly_remainder=remainder,
        wallet_balance=budget_data.wallet_balance,
        savings=budget_data.savings,
        instalments_before_next_payday=inst_before_payday,
        available=avail,
        monthly_purchase_limit=limit,
        monthly_limit_mode=budget.monthly_limit_mode if budget else LimitMode.FIXED,
        monthly_limit_percent=budget.monthly_limit_percent if budget else None,
        monthly_purchase_used=used,
        monthly_purchase_remaining=remaining,
        spendable_now=power.amount,
        spendable_reason=power.reason,
        limit_resets_on=power.limit_resets_on,
        negative_available_warning=is_negative_available(avail),
        salary_received=budget_data.salary_received,
        next_payday=next_payday,
        next_payday_amount=(
            payday_deposit_amount(remainder) if budget_is_set(budget) else ZERO
        ),
        payday_exceeds_remainder=False,
    )


# ── Helpers ───────────────────────────────────────────────────────────


def _profile_response(user: User, today: date) -> FinancialProfileOut:
    return FinancialProfileOut(
        incomes=[IncomeOut(id=i.id, **_income_dict(i)) for i in user.incomes],
        fixed_expenses=[
            FixedExpenseOut(id=e.id, label=e.label, amount=e.amount)
            for e in user.fixed_expenses
        ],
        instalments=[
            InstalmentOut(
                id=inst.id,
                label=inst.label,
                monthly_amount=inst.monthly_amount,
                debit_day=inst.debit_day,
                months_count=inst.months_count,
                start_date=inst.start_date,
                months_remaining=inst.months_remaining(today),
            )
            for inst in user.instalments
        ],
        budget=(
            BudgetOut(
                id=user.budget.id,
                starting_balance=user.budget.starting_balance,
                payday_day=user.budget.payday_day,
                savings=user.budget.savings,
                monthly_purchase_limit=user.budget.monthly_purchase_limit,
                monthly_limit_mode=user.budget.monthly_limit_mode,
                monthly_limit_percent=user.budget.monthly_limit_percent,
                max_instalment=user.budget.max_instalment,
                payment_methods=user.budget.payment_methods,
            )
            if user.budget
            else None
        ),
    )


def _income_dict(i: Income) -> dict:
    return {
        "label": i.label,
        "amount": i.amount,
        "is_variable": i.is_variable,
        "monthly_history": [Decimal(str(v)) for v in i.monthly_history]
        if i.monthly_history
        else [],
    }
