import calendar
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends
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
from app.core.rate_limit import rate_limit
from app.models.catalog import Shop
from app.models.enums import UserStatus
from app.models.profile import Category, Instalment, PastPurchase, user_shops
from app.models.user import User
from app.routers.financial import build_financial_summary
from app.schemas.catalog import ShopRead
from app.schemas.financial import BudgetIn as FinancialBudgetIn
from app.schemas.financial import FinancialProfileIn
from app.schemas.jobs import RescanOut
from app.schemas.preferences import PreferencesReplace, WantedProductInput
from app.services import rescan, shop_link
from app.services.financial import LimitMode
from app.services.financial_profile import apply_financial_profile, save_profile_fields
from app.services.onboarding import sync_setup_flag
from app.services.preferences import (
    apply_preferences,
    check_preferences,
    clean_category_names,
    get_or_create_categories,
)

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
    """What people know about an instalment: how much, which day, how many payments are left."""

    label: str = Field(min_length=1, max_length=100)
    monthly_amount: Decimal = Field(gt=0)
    debit_day: int = Field(ge=1, le=31)
    # Payments still to make, counting this month's if its day has not come yet.
    months_left: int = Field(ge=1, le=600)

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
    # Stored on the budget (payday_day); saved alone, the rest of the budget is untouched.
    salary_day: int | None = Field(default=None, ge=1, le=31)


def _debit_passed(debit_day: int, today: date) -> bool:
    """This month's payment was already taken (day 31 counts as the month's last day)."""
    last_day = calendar.monthrange(today.year, today.month)[1]
    return min(debit_day, last_day) < today.day


def instalment_from_months_left(item: InstalmentIn, today: date) -> dict:
    """Store an instalment as start_date + months_count (the model's shape).

    The plan starts this month; if this month's payment is already taken it is
    counted too, so months_remaining() stays right in the coming months.
    """
    return {
        "label": item.label,
        "monthly_amount": item.monthly_amount,
        "debit_day": item.debit_day,
        "start_date": today.replace(day=1),
        "months_count": item.months_left + (1 if _debit_passed(item.debit_day, today) else 0),
    }


def months_left(instalment: Instalment, today: date) -> int:
    """Payments still to make: the inverse of instalment_from_months_left."""
    remaining = instalment.months_remaining(today)
    if remaining > 0 and _debit_passed(instalment.debit_day, today):
        remaining -= 1
    return remaining


class SetupLineOut(BaseModel):
    label: str
    amount: Decimal


class SetupInstalmentOut(BaseModel):
    label: str
    monthly_amount: Decimal
    debit_day: int
    months_left: int


class SetupFinancesOut(BaseModel):
    incomes: list[SetupLineOut]
    expenses: list[SetupLineOut]
    # Finished instalments (no payment left) are not returned; the next save drops them.
    instalments: list[SetupInstalmentOut]
    salary_day: int | None


@router.get("/finances", response_model=SetupFinancesOut)
def get_finances(user: User = Depends(get_current_user)) -> SetupFinancesOut:
    today = date.today()
    instalments = []
    for item in sorted(user.instalments, key=lambda item: item.id):
        left = months_left(item, today)
        if left > 0:
            instalments.append(
                SetupInstalmentOut(
                    label=item.label,
                    monthly_amount=item.monthly_amount,
                    debit_day=item.debit_day,
                    months_left=left,
                )
            )
    return SetupFinancesOut(
        incomes=[
            SetupLineOut(label=item.label, amount=item.amount)
            for item in sorted(user.incomes, key=lambda item: item.id)
        ],
        expenses=[
            SetupLineOut(label=item.label, amount=item.amount)
            for item in sorted(user.fixed_expenses, key=lambda item: item.id)
        ],
        instalments=instalments,
        salary_day=user.budget.payday_day if user.budget else None,
    )


@router.put("/finances")
def save_finances(
    body: FinancesIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Incomes, fixed expenses, instalments and the salary day, in one transaction."""
    today = date.today()
    apply_financial_profile(
        db,
        user,
        FinancialProfileIn(
            incomes=[item.model_dump() for item in body.incomes],
            fixed_expenses=[item.model_dump() for item in body.expenses],
            instalments=[instalment_from_months_left(item, today) for item in body.instalments],
            # Only payday_day is set, so the rest of the budget is left as it is.
            budget=(
                FinancialBudgetIn(payday_day=body.salary_day)
                if body.salary_day is not None
                else None
            ),
        ),
    )
    return {"ok": True}


# ---------- Budget ----------


class BudgetIn(BaseModel):
    starting_balance: Decimal = Field(ge=0)
    payday_day: int = Field(ge=1, le=31)
    savings: Decimal = Field(ge=0)
    monthly_purchase_limit: Decimal | None = Field(default=None, ge=0)
    # Fixed amount, or a percentage of the money available to spend (rule 2).
    monthly_limit_mode: LimitMode = LimitMode.FIXED
    monthly_limit_percent: Decimal | None = Field(default=None, gt=0, le=100)
    max_instalment: Decimal = Field(ge=0)
    payment_methods: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_limit_percent(self):
        if self.monthly_limit_mode == LimitMode.PERCENT and self.monthly_limit_percent is None:
            raise ValueError("Choose a percentage for the monthly limit")
        return self


class SetupBudgetOut(BaseModel):
    starting_balance: Decimal
    payday_day: int | None
    savings: Decimal
    monthly_purchase_limit: Decimal | None
    monthly_limit_mode: LimitMode
    monthly_limit_percent: Decimal | None
    # The limit in DT today: the fixed amount, or the percentage of the money
    # available to spend (changes with wallet, savings, instalments). None: no limit.
    effective_monthly_limit: Decimal | None
    max_instalment: Decimal | None
    payment_methods: list[str]


@router.get("/budget", response_model=SetupBudgetOut | None)
def get_budget(user: User = Depends(get_current_user)) -> SetupBudgetOut | None:
    budget = user.budget
    if budget is None:
        return None
    summary = build_financial_summary(user)
    return SetupBudgetOut(
        starting_balance=budget.starting_balance,
        payday_day=budget.payday_day,
        savings=budget.savings,
        monthly_purchase_limit=budget.monthly_purchase_limit,
        monthly_limit_mode=budget.monthly_limit_mode,
        monthly_limit_percent=budget.monthly_limit_percent,
        effective_monthly_limit=summary.monthly_purchase_limit,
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


class MyShopsSaved(MyShopsOut):
    """PUT /me/shops: the saved shops and the scan they started, if any."""

    rescan: RescanOut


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


def check_shops(db: Session, shop_ids: list[int]) -> list[int]:
    """Supported, active shops only (raises AppError); returns the sorted unique ids."""
    shop_ids = sorted(set(shop_ids))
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
    return shop_ids


def apply_shops(db: Session, user: User, shop_ids: list[int]) -> None:
    """Replace the user's shops with checked ids; flush, no commit."""
    db.execute(delete(user_shops).where(user_shops.c.user_id == user.id))
    if shop_ids:
        db.execute(
            insert(user_shops),
            [{"user_id": user.id, "shop_id": shop_id} for shop_id in shop_ids],
        )
    db.flush()


@router.put("/me/shops", response_model=MyShopsSaved)
def replace_my_shops(
    body: MyShopsIn,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MyShopsSaved:
    """Replace the user's shops; a change starts a new scan (after the first one)."""
    shop_ids = check_shops(db, body.shop_ids)
    before = rescan.scan_inputs(db, user)
    try:
        apply_shops(db, user, shop_ids)
        sync_setup_flag(db, user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    started = rescan.rescan_if_changed(db, user, before, background_tasks)
    return MyShopsSaved(
        shop_ids=shop_ids, rescan=RescanOut(status=started.status, job_id=started.job_id)
    )


class ShopLinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2048)


class ShopLinkOut(BaseModel):
    status: Literal["added", "existing"]
    shop: ShopRead
    products_found: int


def get_shop_link_checker() -> shop_link.ShopLinkChecker:
    """The link checker (replaced in tests: no DNS, no network)."""
    return shop_link.ShopLinkChecker()


@router.post(
    "/me/shops/link",
    response_model=ShopLinkOut,
    dependencies=[Depends(rate_limit("shop-link", 5, 60))],
)
def add_shop_by_link(
    body: ShopLinkIn,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    checker: shop_link.ShopLinkChecker = Depends(get_shop_link_checker),
) -> ShopLinkOut:
    """Add a shop from a link: a known shop is added to the user's shops; an unknown
    one is read for a few product pages first (at most 20 s) and added only if that works."""
    outcome = shop_link.add_shop_link(db, user, body.url, checker)
    if outcome.product_ids:
        background_tasks.add_task(shop_link.index_new_products, outcome.product_ids)
    return ShopLinkOut(
        status=outcome.status,  # type: ignore[arg-type]
        shop=ShopRead.model_validate(outcome.shop),
        products_found=outcome.products_found,
    )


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


def check_past_purchases(db: Session, items: list[PastPurchaseIn]) -> None:
    """Every category must exist (raises AppError)."""
    category_ids = {item.category_id for item in items if item.category_id}
    if category_ids:
        existing = set(db.scalars(select(Category.id).where(Category.id.in_(category_ids))))
        if existing != category_ids:
            raise AppError(
                422,
                "CATEGORY_NOT_FOUND",
                "One or more categories do not exist",
                field="items",
            )


def apply_past_purchases(db: Session, user: User, items: list[PastPurchaseIn]) -> None:
    """Replace the user's past purchases with checked items; flush, no commit."""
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
            for item in items
        ]
    )
    db.flush()


@router.put("/me/past-purchases", response_model=PastPurchasesOut)
def replace_past_purchases(
    body: PastPurchasesIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PastPurchasesOut:
    check_past_purchases(db, body.items)
    try:
        apply_past_purchases(db, user, body.items)
        db.commit()
    except Exception:
        db.rollback()
        raise

    return PastPurchasesOut(
        items=[PastPurchaseOut.model_validate(item) for item in _past_purchases(db, user)]
    )


# ---------- Shopping screen (step 4), saved in one transaction ----------


class ShoppingIn(BaseModel):
    """Everything on the shopping screen. Either all of it is saved, or nothing."""

    model_config = ConfigDict(extra="forbid")

    categories: list[PositiveId]
    # Categories the user typed because the list lacked them; created if they don't exist.
    new_categories: list[str] = Field(default_factory=list)
    wanted_products: list[WantedProductInput] = Field(default_factory=list)
    shop_ids: list[PositiveId] = Field(default_factory=list)
    past_purchases: list[PastPurchaseIn] = Field(default_factory=list)


class ShoppingSaved(BaseModel):
    ok: bool
    rescan: RescanOut


@router.put("/me/shopping", response_model=ShoppingSaved)
def save_shopping(
    body: ShoppingIn,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ShoppingSaved:
    """Save the shopping section; changed categories, shops or wanted products
    start a new scan (only after the first scan: the scan screen starts that one)."""
    # Everything is checked before anything changes: all of it is saved, or nothing.
    preferences = PreferencesReplace(
        categories=body.categories, wanted_products=body.wanted_products
    )
    categories = check_preferences(db, preferences)
    new_names = clean_category_names(body.new_categories)
    shop_ids = check_shops(db, body.shop_ids)
    check_past_purchases(db, body.past_purchases)
    before = rescan.scan_inputs(db, user)
    try:
        for created in get_or_create_categories(db, new_names):
            if created.id not in {category.id for category in categories}:
                categories.append(created)
        apply_preferences(db, user, preferences, categories)
        apply_shops(db, user, shop_ids)
        apply_past_purchases(db, user, body.past_purchases)
        sync_setup_flag(db, user)
        db.commit()
    except Exception:
        db.rollback()
        raise
    started = rescan.rescan_if_changed(db, user, before, background_tasks)
    return ShoppingSaved(ok=True, rescan=RescanOut(status=started.status, job_id=started.job_id))
