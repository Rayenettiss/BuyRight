from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.models.catalog import Shop
from app.models.enums import UserStatus
from app.models.profile import Category, PastPurchase, user_shops
from app.models.user import User
from app.schemas.financial import BudgetIn as FinancialBudgetIn
from app.schemas.financial import FinancialProfileIn
from app.services.financial_profile import apply_financial_profile, save_profile_fields

router = APIRouter(tags=["setup"])

PositiveId = Annotated[int, Field(gt=0)]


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


class ProfileOut(BaseModel):
    full_name: str | None
    city: str | None
    phone: str | None
    status: UserStatus | None
    photo_url: str | None


@router.get("/profile", response_model=ProfileOut)
def get_profile(user: User = Depends(get_current_user)) -> ProfileOut:
    return ProfileOut(
        full_name=user.full_name,
        city=user.city,
        phone=user.phone,
        status=user.status,
        photo_url=user.photo_url,
    )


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


class SetupLineOut(BaseModel):
    label: str
    amount: Decimal


class SetupInstalmentOut(BaseModel):
    label: str
    monthly_amount: Decimal
    debit_day: int
    months_count: int
    start_date: date


class SetupFinancesOut(BaseModel):
    incomes: list[SetupLineOut]
    expenses: list[SetupLineOut]
    instalments: list[SetupInstalmentOut]


@router.get("/finances", response_model=SetupFinancesOut)
def get_finances(user: User = Depends(get_current_user)) -> SetupFinancesOut:
    return SetupFinancesOut(
        incomes=[
            SetupLineOut(label=item.label, amount=item.amount)
            for item in sorted(user.incomes, key=lambda item: item.id)
        ],
        expenses=[
            SetupLineOut(label=item.label, amount=item.amount)
            for item in sorted(user.fixed_expenses, key=lambda item: item.id)
        ],
        instalments=[
            SetupInstalmentOut(
                label=item.label,
                monthly_amount=item.monthly_amount,
                debit_day=item.debit_day,
                months_count=item.months_count,
                start_date=item.start_date,
            )
            for item in sorted(user.instalments, key=lambda item: item.id)
        ],
    )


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


class SetupBudgetOut(BaseModel):
    starting_balance: Decimal
    payday_amount: Decimal | None
    payday_day: int | None
    savings: Decimal
    monthly_purchase_limit: Decimal | None
    max_instalment: Decimal | None
    payment_methods: list[str]


@router.get("/budget", response_model=SetupBudgetOut | None)
def get_budget(user: User = Depends(get_current_user)) -> SetupBudgetOut | None:
    budget = user.budget
    if budget is None:
        return None
    return SetupBudgetOut(
        starting_balance=budget.starting_balance,
        payday_amount=budget.payday_amount,
        payday_day=budget.payday_day,
        savings=budget.savings,
        monthly_purchase_limit=budget.monthly_purchase_limit,
        max_instalment=budget.max_instalment,
        payment_methods=list(budget.payment_methods or []),
    )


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


# ---------- Shops the user buys from ----------


class MyShopsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shop_ids: list[PositiveId] = Field(default_factory=list)


class MyShopsOut(BaseModel):
    shop_ids: list[int]


def _my_shop_ids(db: Session, user: User) -> list[int]:
    return list(
        db.scalars(
            select(user_shops.c.shop_id)
            .where(user_shops.c.user_id == user.id)
            .order_by(user_shops.c.shop_id)
        )
    )


@router.get("/me/shops", response_model=MyShopsOut)
def get_my_shops(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MyShopsOut:
    return MyShopsOut(shop_ids=_my_shop_ids(db, user))


@router.put("/me/shops", response_model=MyShopsOut)
def replace_my_shops(
    body: MyShopsIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MyShopsOut:
    shop_ids = sorted(set(body.shop_ids))

    if shop_ids:
        supported = set(
            db.scalars(
                select(Shop.id).where(Shop.id.in_(shop_ids), Shop.is_active.is_(True))
            )
        )
        if supported != set(shop_ids):
            raise AppError(
                422,
                "SHOP_NOT_SUPPORTED",
                "One or more shops are not supported",
                field="shop_ids",
            )

    try:
        db.execute(delete(user_shops).where(user_shops.c.user_id == user.id))
        if shop_ids:
            db.execute(
                insert(user_shops),
                [{"user_id": user.id, "shop_id": shop_id} for shop_id in shop_ids],
            )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return MyShopsOut(shop_ids=shop_ids)


# ---------- Products the user already bought ----------


class PastPurchaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Annotated[
        str, StringConstraints(min_length=1, max_length=150, strip_whitespace=True)
    ]
    category_id: PositiveId | None = None
    amount: Annotated[Decimal, Field(ge=0, max_digits=12, decimal_places=3)] | None = None
    purchase_date: date | None = None


class PastPurchasesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PastPurchaseIn]


class PastPurchaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    label: str
    category_id: int | None
    amount: Decimal | None
    purchase_date: date | None


class PastPurchasesOut(BaseModel):
    items: list[PastPurchaseOut]


def _past_purchases(db: Session, user: User) -> list[PastPurchase]:
    return list(
        db.scalars(
            select(PastPurchase)
            .where(PastPurchase.user_id == user.id)
            .order_by(PastPurchase.id)
        )
    )


@router.get("/me/past-purchases", response_model=PastPurchasesOut)
def get_past_purchases(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PastPurchasesOut:
    return PastPurchasesOut(
        items=[PastPurchaseOut.model_validate(item) for item in _past_purchases(db, user)]
    )


@router.put("/me/past-purchases", response_model=PastPurchasesOut)
def replace_past_purchases(
    body: PastPurchasesIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PastPurchasesOut:
    category_ids = {item.category_id for item in body.items if item.category_id}
    if category_ids:
        existing = set(db.scalars(select(Category.id).where(Category.id.in_(category_ids))))
        if existing != category_ids:
            raise AppError(
                422,
                "CATEGORY_NOT_FOUND",
                "One or more categories do not exist",
                field="items",
            )

    try:
        db.execute(delete(PastPurchase).where(PastPurchase.user_id == user.id))
        db.add_all(
            [
                PastPurchase(
                    user_id=user.id,
                    label=item.label,
                    category_id=item.category_id,
                    amount=item.amount,
                    purchase_date=item.purchase_date,
                )
                for item in body.items
            ]
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    return PastPurchasesOut(
        items=[PastPurchaseOut.model_validate(item) for item in _past_purchases(db, user)]
    )
