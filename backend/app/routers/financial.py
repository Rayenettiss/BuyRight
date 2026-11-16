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
from app.models.profile import Budget, FixedExpense, Income, Instalment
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
from app.services.financial import (
    BudgetData,
    IncomeData,
    InstalmentData,
    available_to_spend,
    instalments_before_next_payday,
    is_negative_available,
    monthly_remainder,
    payday_exceeds_remainder,
    total_fixed_expenses,
    total_income,
    total_instalment_payments,
)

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

    # ── Incomes ───────────────────────────────────────────────────────
    if body.incomes is not None:
        # delete-and-recreate: simple, correct, and the list is small
        db.query(Income).filter(Income.user_id == user.id).delete()
        for item in body.incomes:
            db.add(Income(user_id=user.id, **item.model_dump()))

    # ── Fixed expenses ────────────────────────────────────────────────
    if body.fixed_expenses is not None:
        db.query(FixedExpense).filter(FixedExpense.user_id == user.id).delete()
        for item in body.fixed_expenses:
            db.add(FixedExpense(user_id=user.id, **item.model_dump()))

    # ── Instalments ───────────────────────────────────────────────────
    if body.instalments is not None:
        db.query(Instalment).filter(Instalment.user_id == user.id).delete()
        for item in body.instalments:
            db.add(Instalment(user_id=user.id, **item.model_dump()))

    # ── Budget (one per user → upsert) ───────────────────────────────
    if body.budget is not None:
        budget = db.query(Budget).filter(Budget.user_id == user.id).first()
        data = body.budget.model_dump()
        if budget is None:
            budget = Budget(user_id=user.id, **data)
            db.add(budget)
        else:
            for key, val in data.items():
                setattr(budget, key, val)

    db.commit()

    # Refresh so relationships are up-to-date
    db.refresh(user)

    return _profile_response(user, today)


# ── GET /me/financial-summary ─────────────────────────────────────────

@router.get("/financial-summary", response_model=FinancialSummaryOut)
def get_financial_summary(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> FinancialSummaryOut:
    """Return the monthly remainder and the available amount.

    Rules 1, 2, 6, 7, 8.
    """
    today = date.today()

    income_data = [
        IncomeData(
            amount=i.amount,
            is_variable=i.is_variable,
            monthly_history=[Decimal(str(v)) for v in i.monthly_history] if i.monthly_history else [],
        )
        for i in user.incomes
    ]
    expense_amounts = [e.amount for e in user.fixed_expenses]
    instalment_data = [
        InstalmentData(
            monthly_amount=inst.monthly_amount,
            debit_day=inst.debit_day,
            months_remaining=inst.months_remaining(today),
        )
        for inst in user.instalments
    ]

    budget = user.budget
    budget_data = BudgetData(
        wallet_balance=budget.starting_balance if budget else ZERO,
        payday_amount=budget.payday_amount if budget else None,
        payday_day=budget.payday_day if budget else None,
        savings=budget.savings if budget else ZERO,
        monthly_purchase_limit=budget.monthly_purchase_limit if budget else None,
        max_instalment=budget.max_instalment if budget else None,
    )

    inc_total = total_income(income_data)
    exp_total = total_fixed_expenses(expense_amounts)
    inst_total = total_instalment_payments(instalment_data)
    remainder = monthly_remainder(income_data, expense_amounts, instalment_data)
    avail = available_to_spend(budget_data, instalment_data, today)

    # Recompute the component so the response is transparent
    inst_before_payday = instalments_before_next_payday(instalment_data, today, budget_data.payday_day)

    limit = budget_data.monthly_purchase_limit
    used = ZERO  # will be filled when wallet transactions land
    remaining = (limit - used) if limit is not None else None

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
        monthly_purchase_used=used,
        monthly_purchase_remaining=remaining,
        negative_available_warning=is_negative_available(avail),
        payday_exceeds_remainder=payday_exceeds_remainder(
            budget_data.payday_amount, remainder
        ),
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
                payday_amount=user.budget.payday_amount,
                payday_day=user.budget.payday_day,
                savings=user.budget.savings,
                monthly_purchase_limit=user.budget.monthly_purchase_limit,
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
        "monthly_history": [Decimal(str(v)) for v in i.monthly_history] if i.monthly_history else [],
    }
