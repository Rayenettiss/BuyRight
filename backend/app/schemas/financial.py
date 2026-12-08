"""Pydantic schemas for the financial-profile endpoints (M4-03).

PUT  /me/financial-profile  → FinancialProfileIn
GET  /me/financial-summary  → FinancialSummaryOut

Business rules implemented:
  Rule 1  — monthly_remainder = incomes + other_incomes − fixed_expenses − instalments
  Rule 2  — available = wallet_balance − savings − instalments still owed this pay cycle
  Rule 6  — if available < 0 → warning flag
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator

from app.services.financial import LimitMode, SpendReason

# ── Nested sub-schemas ────────────────────────────────────────────────

class IncomeIn(BaseModel):
    label: str = Field(..., max_length=100, examples=["Salary"])
    amount: Decimal = Field(..., ge=0, examples=[1800])
    is_variable: bool = False
    monthly_history: list[Decimal] = Field(default_factory=list)


class FixedExpenseIn(BaseModel):
    label: str = Field(..., max_length=100, examples=["Rent"])
    amount: Decimal = Field(..., ge=0, examples=[450])


class InstalmentIn(BaseModel):
    label: str = Field(..., max_length=100, examples=["Phone plan"])
    monthly_amount: Decimal = Field(..., ge=0, examples=[150])
    debit_day: int = Field(..., ge=1, le=31, examples=[5])
    months_count: int = Field(..., ge=1, examples=[12])
    start_date: date = Field(..., examples=["2026-09-05"])


class BudgetIn(BaseModel):
    starting_balance: Decimal = Field(Decimal("0"), examples=[500])
    payday_day: int | None = Field(None, ge=1, le=31, examples=[25])
    savings: Decimal = Field(Decimal("0"), ge=0, examples=[200])
    monthly_purchase_limit: Decimal | None = Field(None, ge=0, examples=[600])
    # "fixed": monthly_purchase_limit. "percent": monthly_limit_percent % of the money
    # available to spend this month (rule 2 + purchases already counted), recomputed
    # when the wallet, savings or instalments change.
    monthly_limit_mode: LimitMode = LimitMode.FIXED
    monthly_limit_percent: Decimal | None = Field(None, gt=0, le=100, examples=[30])
    max_instalment: Decimal | None = Field(None, ge=0, examples=[280])
    payment_methods: list[str] = Field(default_factory=list, examples=[["cash", "card"]])

    @model_validator(mode="after")
    def percent_needs_a_value(self) -> BudgetIn:
        if self.monthly_limit_mode == LimitMode.PERCENT and self.monthly_limit_percent is None:
            raise ValueError("Choose a percentage for the monthly limit")
        return self


# ── Top-level request body ────────────────────────────────────────────

class FinancialProfileIn(BaseModel):
    """Full financial profile payload for PUT /me/financial-profile.

    Every section is optional so the user can complete the profile
    incrementally (feature 7 — skip for now).
    """

    incomes: list[IncomeIn] | None = None
    fixed_expenses: list[FixedExpenseIn] | None = None
    instalments: list[InstalmentIn] | None = None
    budget: BudgetIn | None = None


# ── Response schemas ──────────────────────────────────────────────────

class IncomeOut(IncomeIn):
    id: int


class FixedExpenseOut(FixedExpenseIn):
    id: int


class InstalmentOut(InstalmentIn):
    id: int
    months_remaining: int


class BudgetOut(BudgetIn):
    id: int


class FinancialProfileOut(BaseModel):
    """Returned after a successful PUT."""

    incomes: list[IncomeOut]
    fixed_expenses: list[FixedExpenseOut]
    instalments: list[InstalmentOut]
    budget: BudgetOut | None


class FinancialSummaryOut(BaseModel):
    """GET /me/financial-summary — the numbers the user sees at a glance.

    Rules:
      1  monthly_remainder = total_incomes − total_fixed_expenses − total_instalments
      2  available = wallet_balance − savings − instalments_before_next_payday
         (the instalments still owed this pay cycle; 0 once the salary is deposited)
      6  negative_available_warning is True when available < 0

    Percent mode: monthly_purchase_limit = floor(p% × (available + monthly_purchase_used)).
    """

    total_incomes: Decimal
    total_fixed_expenses: Decimal
    total_instalments: Decimal
    monthly_remainder: Decimal          # rule 1

    wallet_balance: Decimal
    savings: Decimal
    instalments_before_next_payday: Decimal
    available: Decimal                  # rule 2

    monthly_purchase_limit: Decimal | None   # the limit in DT (computed in percent mode from available + used)
    monthly_limit_mode: LimitMode
    monthly_limit_percent: Decimal | None
    monthly_purchase_used: Decimal      # purchases counted against the limit this month
    monthly_purchase_remaining: Decimal | None

    # What one purchase can cost today and still fit: min(available, limit left),
    # never below 0 — the same rule as the verdicts (rules 2, 4, 10).
    spendable_now: Decimal
    # available, monthly_limit, limit_reached, negative_available, and no_remainder
    # (percent limit that rounds to 0 DT: too little money available)
    spendable_reason: SpendReason
    limit_resets_on: date | None

    negative_available_warning: bool    # rule 6
    payday_exceeds_remainder: bool      # rule 7, deprecated (#115): always False

    # The salary: what the next salary day adds to the wallet (rule 1 remainder, >= 0).
    salary_received: bool               # this pay cycle's salary is already deposited
    next_payday: date | None            # next salary day (None without a salary day)
    next_payday_amount: Decimal         # 0 until the budget screen is saved
