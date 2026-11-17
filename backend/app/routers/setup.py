from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.enums import UserStatus
from app.models.user import User
from app.schemas.financial import BudgetIn as FinancialBudgetIn
from app.schemas.financial import FinancialProfileIn
from app.services.financial_profile import apply_financial_profile, save_profile_fields

router = APIRouter(tags=["setup"])


# ---------- Profile ----------


class ProfileIn(BaseModel):
    full_name: str = Field(min_length=1, max_length=120)
    city: str = Field(min_length=1, max_length=80)
    phone: str | None = Field(default=None, max_length=20)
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
    save_profile_fields(
        db,
        user,
        {
            "full_name": body.full_name,
            "city": body.city,
            "phone": body.phone,
            "status": body.status,
        },
    )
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
    apply_financial_profile(
        db,
        user,
        FinancialProfileIn(
            incomes=[item.model_dump() for item in body.incomes],
            fixed_expenses=[item.model_dump() for item in body.expenses],
            instalments=[item.model_dump() for item in body.instalments],
        ),
    )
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
    apply_financial_profile(
        db,
        user,
        FinancialProfileIn(budget=FinancialBudgetIn(**body.model_dump())),
    )
    return {"ok": True}
