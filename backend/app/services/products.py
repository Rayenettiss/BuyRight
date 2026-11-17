"""Personal product list (M5-04): catalog products + the user's verdict.

The verdict depends on the user's money, so it can't be computed in SQL.
SQL narrows the products (category, shop, search, active shops, available
offers); verdicts, verdict filtering, sorting and paging happen in Python.
That is fine at catalog sizes of a few thousand products; past that, verdicts
should be cached per user.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Product, ProductOffer, Shop
from app.models.user import User
from app.schemas.products import ProductSort
from app.services.financial import (
    BudgetData,
    IncomeData,
    InstalmentData,
    available_to_spend,
    monthly_remainder,
)
from app.verdict.engine import compute_verdict
from app.verdict.types import FinancialContext, ProductCandidate, Verdict, VerdictResult

ZERO = Decimal("0")

# An unavailable offer is never recommended or used for a verdict.
UNAVAILABLE = "unavailable"

# Rule 13: products are ranked by verdict first.
VERDICT_RANK: dict[Verdict | None, int] = {
    Verdict.IN_BUDGET: 0,
    Verdict.STRETCH: 1,
    Verdict.OVER_BUDGET: 2,
    None: 3,
}


@dataclass(frozen=True)
class RatedProduct:
    product: Product
    best_offer: ProductOffer | None
    result: VerdictResult
    score: int | None = None  # set by the scoring task


# ── Financial context ────────────────────────────────────────────────


def build_financial_context(user: User, today: date | None = None) -> FinancialContext:
    """The user's money snapshot for the verdict engine (same maths as
    GET /me/financial-summary)."""
    today = today or date.today()
    budget = user.budget

    incomes = [
        IncomeData(
            amount=item.amount,
            is_variable=item.is_variable,
            monthly_history=[Decimal(str(v)) for v in item.monthly_history]
            if item.monthly_history
            else [],
        )
        for item in user.incomes
    ]
    expenses = [item.amount for item in user.fixed_expenses]
    instalments = [
        InstalmentData(
            monthly_amount=item.monthly_amount,
            debit_day=item.debit_day,
            months_remaining=item.months_remaining(today),
        )
        for item in user.instalments
    ]
    budget_data = BudgetData(
        wallet_balance=budget.starting_balance if budget else ZERO,
        payday_amount=budget.payday_amount if budget else None,
        payday_day=budget.payday_day if budget else None,
        savings=budget.savings if budget else ZERO,
        monthly_purchase_limit=budget.monthly_purchase_limit if budget else None,
        max_instalment=budget.max_instalment if budget else None,
    )

    # Purchases made this month will come from the wallet; none are tracked yet.
    used_this_month = ZERO
    limit = budget.monthly_purchase_limit if budget else None

    return FinancialContext(
        has_budget=budget is not None,
        available_amount=available_to_spend(budget_data, instalments, today),
        monthly_limit_remaining=(limit - used_this_month) if limit is not None else None,
        next_payday_amount=(budget.payday_amount or ZERO) if budget else ZERO,
        max_instalment=(budget.max_instalment or ZERO) if budget else ZERO,
        monthly_remainder=monthly_remainder(incomes, expenses, instalments),
    )


# ── Offers and verdicts ──────────────────────────────────────────────


def _usable(offer: ProductOffer, shop_id: int | None = None) -> bool:
    return (
        offer.shop.is_active
        and offer.availability != UNAVAILABLE
        and (shop_id is None or offer.shop_id == shop_id)
    )


def best_offer(product: Product, shop_id: int | None = None) -> ProductOffer | None:
    """Cheapest usable offer; ties go to the lowest offer id (stable)."""
    offers = [offer for offer in product.offers if _usable(offer, shop_id)]
    return min(offers, key=lambda offer: (offer.price, offer.id), default=None)


def rate(product: Product, ctx: FinancialContext, shop_id: int | None = None) -> RatedProduct:
    offer = best_offer(product, shop_id)
    if offer is None:
        return RatedProduct(
            product=product,
            best_offer=None,
            result=VerdictResult(
                verdict=None,
                reason="Ce produit n'est disponible dans aucune boutique active.",
                cash_allowed=False,
            ),
        )
    # Shops don't publish instalment plans in the catalog yet.
    return RatedProduct(
        product=product,
        best_offer=offer,
        result=compute_verdict(ctx, ProductCandidate(price=offer.price)),
    )


# ── List and detail ──────────────────────────────────────────────────


def _sort_key(sort: ProductSort):
    def price(item: RatedProduct) -> Decimal:
        assert item.best_offer is not None  # listed products always have one
        return item.best_offer.price

    def by_verdict(item: RatedProduct):
        # Score is None until the scoring task lands: -1 keeps the order stable.
        score = item.score if item.score is not None else -1
        return (VERDICT_RANK[item.result.verdict], -score, price(item), item.product.id)

    if sort is ProductSort.PRICE_ASC:
        return lambda item: (price(item), item.product.id)
    if sort is ProductSort.PRICE_DESC:
        return lambda item: (-price(item), item.product.id)
    if sort is ProductSort.SCORE:
        return lambda item: (
            -(item.score if item.score is not None else -1),
            *by_verdict(item),
        )
    return by_verdict


def list_products(
    db: Session,
    user: User,
    *,
    page: int = 1,
    page_size: int = 20,
    category_id: int | None = None,
    shop_id: int | None = None,
    verdicts: list[Verdict] | None = None,
    search: str | None = None,
    sort: ProductSort = ProductSort.VERDICT,
    today: date | None = None,
) -> tuple[list[RatedProduct], int, bool]:
    """Returns (page of rated products, total after filters, has_budget)."""
    # Only products with at least one usable offer (EXISTS, not JOIN + DISTINCT:
    # products.specifications is JSON, which Postgres can't compare for DISTINCT).
    usable_offer = (
        select(ProductOffer.id)
        .join(ProductOffer.shop)
        .where(
            ProductOffer.product_id == Product.id,
            Shop.is_active.is_(True),
            ProductOffer.availability != UNAVAILABLE,
        )
    )
    if shop_id is not None:
        usable_offer = usable_offer.where(ProductOffer.shop_id == shop_id)

    stmt = (
        select(Product)
        .where(usable_offer.exists())
        .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    )
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(term), Product.brand.ilike(term)))

    ctx = build_financial_context(user, today)
    rated = [rate(product, ctx, shop_id) for product in db.scalars(stmt).all()]
    rated = [item for item in rated if item.best_offer is not None]

    if verdicts:
        wanted = set(verdicts)
        rated = [item for item in rated if item.result.verdict in wanted]

    rated.sort(key=_sort_key(sort))
    start = (page - 1) * page_size
    return rated[start : start + page_size], len(rated), ctx.has_budget


def get_product(
    db: Session, user: User, product_id: int, today: date | None = None
) -> tuple[RatedProduct, bool] | None:
    product = db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    )
    if product is None:
        return None
    ctx = build_financial_context(user, today)
    return rate(product, ctx), ctx.has_budget