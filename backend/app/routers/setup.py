
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.enums import UserStatus
from app.models.profile import Budget, FixedExpense, Income, Instalment
from app.models.user import User

router = APIRouter(tags=["setup"])


# ---------- Profile ----------

class ProfileIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=30)
    status: UserStatus

    @field_validator("full_name", "city")
    @classmethod
    def validate_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty")
        return value


@router.put("/profile")
def save_profile(
    body: ProfileIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user.full_name = body.full_name
    user.city = body.city
    user.phone = body.phone
    user.status = body.status

    db.commit()
    return {"ok": True}


# ---------- Incomes / expenses / instalments ----------

class LineIn(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    amount: Decimal = Field(ge=0)

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Label cannot be empty")
        return value


class InstalmentIn(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    monthly_amount: Decimal = Field(ge=0)
    debit_day: int = Field(ge=1, le=31)
    months_count: int = Field(gt=0)
    start_date: date

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Label cannot be empty")
        return value


class FinancesIn(BaseModel):
    incomes: list[LineIn] = Field(min_length=1)
    expenses: list[LineIn] = Field(default_factory=list)
    instalments: list[InstalmentIn] = Field(default_factory=list)


@router.put("/finances")
def save_finances(
    body: FinancesIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    # Delete the previous records belonging to this user.
    db.execute(delete(Income).where(Income.user_id == user.id))
    db.execute(delete(FixedExpense).where(FixedExpense.user_id == user.id))
    db.execute(delete(Instalment).where(Instalment.user_id == user.id))

    # Insert the new records.
    db.add_all([
        Income(user_id=user.id, label=item.label, amount=item.amount)
        for item in body.incomes
    ])

    db.add_all([
        FixedExpense(user_id=user.id, label=item.label, amount=item.amount)
        for item in body.expenses
    ])

    db.add_all([
        Instalment(
            user_id=user.id,
            label=item.label,
            monthly_amount=item.monthly_amount,
            debit_day=item.debit_day,
            months_count=item.months_count,
            start_date=item.start_date,
        )
        for item in body.instalments
    ])

    db.commit()
    return {"ok": True}


# ---------- Budget ----------

class BudgetIn(BaseModel):
    starting_balance: Decimal = Field(ge=0)
    payday_amount: Decimal = Field(ge=0)
    payday_day: int = Field(ge=1, le=31)
    savings: Decimal = Field(ge=0)
    monthly_purchase_limit: Decimal = Field(ge=0)
    max_instalment: Decimal = Field(ge=0)
    payment_methods: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_savings(self):
        if self.savings > self.starting_balance + self.payday_amount:
            raise ValueError("Savings cannot exceed the money available")
        return self


@router.put("/budget")
def save_budget(
    body: BudgetIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = user.budget

    if budget is None:
        budget = Budget(user_id=user.id)
        db.add(budget)

    for field, value in body.model_dump().items():
        setattr(budget, field, value)

    db.commit()
    return {"ok": True}
