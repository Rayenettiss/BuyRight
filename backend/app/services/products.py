"""Personal product list (M5-04, M5-03): catalog products + the user's verdict and score.

The verdict depends on the user's money, so it can't be computed in SQL.
SQL narrows the products (category, shop, search, active shops, available
offers); verdicts, verdict filtering, sorting and paging happen in Python.
That is fine at catalog sizes of a few thousand products; past that, verdicts
and scores should be cached per user.

The score (rule 15) is computed on the *whole* scored set (every product with
a usable offer, each on its best offer across all active shops) before any
category, verdict, search or shop filter, so a product has the same score in
the list, with or without filters, and in its detail.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal

from qdrant_client import QdrantClient
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Product, ProductOffer, Shop
from app.models.user import User
from app.schemas.products import ProductSort
from app.scoring.types import Reason, ScoreBreakdown, ScoreResult
from app.services.embedder import Embedder
from app.services.financial import (
    BudgetData,
    IncomeData,
    InstalmentData,
    available_to_spend,
    monthly_remainder,
)
from app.services.onboarding import verdicts_ready
from app.services.recommendations import score_rated
from app.verdict.engine import compute_verdict
from app.verdict.types import FinancialContext, ProductCandidate, Verdict, VerdictResult

ZERO = Decimal("0")

# An unavailable offer is never recommended or used for a verdict.
UNAVAILABLE = "unavailable"

# Rule 14: products are ranked by verdict first.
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
    score: int | None = None  # rule 15; None when the product has no usable offer
    breakdown: ScoreBreakdown | None = None
    reasons: tuple[Reason, ...] = ()


def with_score(item: RatedProduct, scores: dict[int, ScoreResult]) -> RatedProduct:
    """The rated product with its score, breakdown and reasons (if it has any)."""
    scored = scores.get(item.product.id)
    if scored is None:
        return item
    return replace(item, score=scored.score, breakdown=scored.breakdown, reasons=scored.reasons)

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
        # Rule 20: verdicts only once the money and budget screens are saved
        # (a budget row created by the salary day alone is not a budget).
        has_budget=verdicts_ready(user),
        available_amount=available_to_spend(budget_data, instalments, today),
        monthly_limit_remaining=(limit - used_this_month) if limit is not None else None,
        next_payday_amount=(budget.payday_amount or ZERO) if budget else ZERO,
        max_instalment=(budget.max_instalment or ZERO) if budget else ZERO,
        monthly_remainder=monthly_remainder(incomes, expenses, instalments),
    )


# ── Offers and verdicts ──────────────────────────────────────────────


def _usable(
    offer: ProductOffer,
    shop_id: int | None = None,
    shop_ids: Collection[int] | None = None,
) -> bool:
    return (
        offer.shop.is_active
        and offer.availability != UNAVAILABLE
        and (shop_id is None or offer.shop_id == shop_id)
        and (shop_ids is None or offer.shop_id in shop_ids)
    )


def best_offer(
    product: Product,
    shop_id: int | None = None,
    shop_ids: Collection[int] | None = None,
) -> ProductOffer | None:
    """Cheapest usable offer (in the given shop(s), if any); ties go to the lowest offer id."""
    offers = [offer for offer in product.offers if _usable(offer, shop_id, shop_ids)]
    return min(offers, key=lambda offer: (offer.price, offer.id), default=None)


def rate(
    product: Product,
    ctx: FinancialContext,
    shop_id: int | None = None,
    shop_ids: Collection[int] | None = None,
) -> RatedProduct:
    offer = best_offer(product, shop_id, shop_ids)
    if offer is None:
        return RatedProduct(
            product=product,
            best_offer=None,
            result=VerdictResult(
                verdict=None,
                reason="This product is not available in any active shop.",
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


def last_seen_at(product: Product) -> datetime | None:
    """When a shop last read one of the product's offers (the freshest), if ever."""
    seen = [o.last_checked_at for o in product.offers if o.last_checked_at is not None]
    return max(seen, default=None)


def sort_key(sort: ProductSort):
    def price(item: RatedProduct) -> Decimal:
        assert item.best_offer is not None  # listed products always have one
        return item.best_offer.price

    def by_verdict(item: RatedProduct):
        # Rule 14: verdict tier, then the better score, then the cheaper price.
        score = item.score if item.score is not None else -1
        return (VERDICT_RANK[item.result.verdict], -score, price(item), item.product.id)

    if sort is ProductSort.NEWEST:
        def newest(item: RatedProduct):
            seen = last_seen_at(item.product)
            # Never-read products come last; ties: the later-saved (higher id) first.
            return (seen is None, -(seen.timestamp()) if seen else 0.0, -item.product.id)

        return newest
    if sort is ProductSort.PRICE_ASC:
        return lambda item: (price(item), item.product.id)
    if sort is ProductSort.PRICE_DESC:
        return lambda item: (-price(item), item.product.id)
    if sort is ProductSort.SCORE:
        return lambda item: (
            -(item.score if item.score is not None else -1),
            *by_verdict(item),
        )
    if sort is ProductSort.NAME_ASC:
        return lambda item: ((item.product.name or "").casefold(), item.product.id)
    return by_verdict


def load_scored_set(
    db: Session,
    user: User,
    ctx: FinancialContext,
    qdrant: QdrantClient | None,
    embedder: Embedder | None,
) -> tuple[list[RatedProduct], dict[int, ScoreResult]]:
    """Every product with a usable offer, rated on its best offer across all
    active shops, and the scores of that set (the scored set, D6).

    The rated list is returned so a caller can filter it in Python without
    loading the catalog a second time (its products carry offers, shops and
    category).
    """
    usable_offer = (
        select(ProductOffer.id)
        .join(ProductOffer.shop)
        .where(
            ProductOffer.product_id == Product.id,
            Shop.is_active.is_(True),
            ProductOffer.availability != UNAVAILABLE,
        )
    )
    products = db.scalars(
        select(Product)
        .where(usable_offer.exists())
        .options(
            selectinload(Product.offers).selectinload(ProductOffer.shop),
            selectinload(Product.category),
        )
    ).all()
    rated = [rate(product, ctx) for product in products]
    return rated, score_rated(db, user, ctx, rated, qdrant, embedder)


def score_catalog(
    db: Session,
    user: User,
    ctx: FinancialContext,
    qdrant: QdrantClient | None,
    embedder: Embedder | None,
) -> dict[int, ScoreResult]:
    """Scores of every product with a usable offer (the scored set, D6).

    Each product is rated on its best offer across all active shops, whatever
    shop the caller filters on.
    """
    return load_scored_set(db, user, ctx, qdrant, embedder)[1]


def list_products(
    db: Session,
    user: User,
    *,
    page: int = 1,
    page_size: int = 20,
    category_id: int | None = None,
    shop_id: int | None = None,
    verdicts: list[Verdict] | None = None,
    has_verdict: bool | None = None,
    search: str | None = None,
    sort: ProductSort = ProductSort.VERDICT,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> tuple[list[RatedProduct], int, bool]:
    """Returns (page of rated products, total after filters, has_budget).

    *qdrant* and *embedder* feed the semantic part of the score; without them
    (or if they fail) the score is still computed, minus that part.
    """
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
    scores = score_catalog(db, user, ctx, qdrant, embedder)
    rated = [rate(product, ctx, shop_id) for product in db.scalars(stmt).all()]
    rated = [with_score(item, scores) for item in rated if item.best_offer is not None]

    if verdicts:
        wanted = set(verdicts)
        rated = [item for item in rated if item.result.verdict in wanted]
    if has_verdict is False:
        rated = [item for item in rated if item.result.verdict is None]
    elif has_verdict is True:
        rated = [item for item in rated if item.result.verdict is not None]

    rated.sort(key=sort_key(sort))
    start = (page - 1) * page_size
    return rated[start : start + page_size], len(rated), ctx.has_budget


def get_product(
    db: Session,
    user: User,
    product_id: int,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> tuple[RatedProduct, bool] | None:
    product = db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    )
    if product is None:
        return None
    ctx = build_financial_context(user, today)
    item = rate(product, ctx)
    if item.best_offer is None:
        return item, ctx.has_budget  # nothing to buy: no score, no reasons
    scores = score_catalog(db, user, ctx, qdrant, embedder)
    return with_score(item, scores), ctx.has_budget