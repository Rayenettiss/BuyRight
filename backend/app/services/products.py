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
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import WantedProduct, user_categories, user_shops
from app.models.user import User
from app.schemas.products import ProductSort
from app.scoring.types import Reason, ScoreBreakdown, ScoreResult
from app.services import offer_check
from app.services import payday as payday_service
from app.services.embedder import Embedder
from app.services.financial import (
    BudgetData,
    IncomeData,
    available_to_spend,
    effective_monthly_limit,
    monthly_remainder,
    payday_deposit_amount,
    percent_limit_base,
)
from app.services.offer_check import CheckerFactory
from app.services.onboarding import verdicts_ready
from app.services.recommendations import score_rated
from app.services.wallet import monthly_purchase_used
from app.verdict.engine import compute_verdict
from app.verdict.types import FinancialContext, ProductCandidate, Verdict, VerdictResult

ZERO = Decimal("0")

# An unavailable offer is never recommended or used for a verdict.
UNAVAILABLE = "unavailable"

# Offers of the demo catalog (scripts/adapters/demo.py) link to pages that do
# not exist on the real shops: never listed.
DEMO_PREFIX = "demo:"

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
    instalments = [payday_service.instalment_data(item, today) for item in user.instalments]
    budget_data = BudgetData(
        wallet_balance=budget.starting_balance if budget else ZERO,
        payday_day=budget.payday_day if budget else None,
        savings=budget.savings if budget else ZERO,
        monthly_purchase_limit=budget.monthly_purchase_limit if budget else None,
        max_instalment=budget.max_instalment if budget else None,
        salary_received=payday_service.salary_received_this_cycle(user, today),
        owed_since=payday_service.owed_since(budget),
    )

    used_this_month = monthly_purchase_used(
        getattr(user, "wallet_transactions", ()) or (), today
    )
    remainder = monthly_remainder(incomes, expenses, instalments)
    available = available_to_spend(budget_data, instalments, today)
    limit = (
        effective_monthly_limit(
            budget.monthly_limit_mode,
            budget.monthly_purchase_limit,
            budget.monthly_limit_percent,
            percent_limit_base(available, used_this_month),
        )
        if budget
        else None
    )

    return FinancialContext(
        # Rule 20: verdicts only once the money and budget screens are saved
        # (a budget row created by the salary day alone is not a budget).
        has_budget=verdicts_ready(user),
        available_amount=available,
        monthly_limit_remaining=(limit - used_this_month) if limit is not None else None,
        # Rule 11 (a): the real next salary, the rule 1 remainder (0 until verdicts are ready).
        next_payday_amount=(
            payday_deposit_amount(remainder)
            if verdicts_ready(user) and budget is not None and budget.payday_day
            else ZERO
        ),
        max_instalment=(budget.max_instalment or ZERO) if budget else ZERO,
        monthly_remainder=remainder,
    )


# ── Offers and verdicts ──────────────────────────────────────────────


def _usable(
    offer: ProductOffer,
    shop_id: int | None = None,
    shop_ids: Collection[int] | None = None,
) -> bool:
    """An offer a user can act on: active shop, not unavailable, a real price
    and a real link to the shop (same rules as ``usable_offer_clause``)."""
    return (
        offer.shop.is_active
        and offer.availability != UNAVAILABLE
        and offer.price > ZERO
        and (offer.product_url or "").startswith(("http://", "https://"))
        and not offer.external_id.startswith(DEMO_PREFIX)
        and (shop_id is None or offer.shop_id == shop_id)
        and (shop_ids is None or offer.shop_id in shop_ids)
    )


def usable_offer_clause():
    """SQL conditions of ``_usable`` (the shop must be joined)."""
    return and_(
        Shop.is_active.is_(True),
        ProductOffer.availability != UNAVAILABLE,
        ProductOffer.price > ZERO,
        or_(
            ProductOffer.product_url.startswith("http://"),
            ProductOffer.product_url.startswith("https://"),
        ),
        ~ProductOffer.external_id.startswith(DEMO_PREFIX),
    )


def complete_product_clause():
    """A product worth listing has a name and an image (the offer brings the
    price and the link)."""
    return and_(
        func.length(func.trim(Product.name)) > 0,
        Product.image_url.is_not(None),
        func.length(func.trim(Product.image_url)) > 0,
    )


def is_complete(product: Product) -> bool:
    return bool((product.name or "").strip()) and bool((product.image_url or "").strip())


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


# ── The user's scope ─────────────────────────────────────────────────


def selected_shop_ids(db: Session, user: User) -> set[int]:
    """The user's selected shops that are active (rule 31)."""
    return set(
        db.scalars(
            select(Shop.id)
            .join(user_shops, user_shops.c.shop_id == Shop.id)
            .where(user_shops.c.user_id == user.id, Shop.is_active.is_(True))
        )
    )


def selected_category_ids(db: Session, user: User) -> set[int]:
    """The categories the user picked, plus those of their wanted products.

    The catalog is shared by every user (preloads and other users' scans fill
    it), so the personal list keeps only what this user asked for (doc 03,
    step 1: drop products outside the selected categories).
    """
    picked = db.scalars(
        select(user_categories.c.category_id).where(user_categories.c.user_id == user.id)
    )
    wanted = db.scalars(
        select(WantedProduct.category_id).where(
            WantedProduct.user_id == user.id, WantedProduct.category_id.is_not(None)
        )
    )
    return set(picked) | set(wanted)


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
        .where(ProductOffer.product_id == Product.id, usable_offer_clause())
    )
    products = db.scalars(
        select(Product)
        .where(usable_offer.exists(), complete_product_clause())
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
    ctx = build_financial_context(user, today)

    # Only the user's own scope: their categories, offers from their shops.
    # Nothing picked yet (a new account) means an empty list, not the
    # products other users' scans brought in.
    shops = selected_shop_ids(db, user)
    if shop_id is not None:
        shops &= {shop_id}
    categories = selected_category_ids(db, user)
    if category_id is not None:
        categories &= {category_id}
    if not shops or not categories:
        return [], 0, ctx.has_budget

    # Only products with at least one usable offer (EXISTS, not JOIN + DISTINCT:
    # products.specifications is JSON, which Postgres can't compare for DISTINCT).
    usable_offer = (
        select(ProductOffer.id)
        .join(ProductOffer.shop)
        .where(
            ProductOffer.product_id == Product.id,
            usable_offer_clause(),
            ProductOffer.shop_id.in_(shops),
        )
    )
    stmt = (
        select(Product)
        .where(
            usable_offer.exists(),
            complete_product_clause(),
            Product.category_id.in_(categories),
        )
        .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    )
    if search:
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(Product.name.ilike(term), Product.brand.ilike(term)))

    scores = score_catalog(db, user, ctx, qdrant, embedder)
    # The verdict uses the cheapest offer among the user's shops (as search does).
    rated = [rate(product, ctx, shop_ids=shops) for product in db.scalars(stmt).all()]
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


#: Offers checked at most per product page (the user is waiting).
MAX_PRICE_CHECKS = 2


def _recheck_stale_price(
    db: Session, item: RatedProduct, ctx: FinancialContext, checker: CheckerFactory
) -> RatedProduct:
    """M7-04: a "Fits your budget" verdict on a price older than 24 hours is
    shown only after the shop page is read again. A removed page marks the
    offer unavailable and the next best offer is rated (and checked) instead."""
    for _ in range(MAX_PRICE_CHECKS):
        offer = item.best_offer
        if offer is None or item.result.verdict is not Verdict.IN_BUDGET:
            break
        if not offer_check.is_stale(offer):
            break
        result = offer_check.check_offer(db, offer, factory=checker)
        db.commit()
        item = rate(item.product, ctx)
        if result.status is not offer_check.CheckStatus.GONE:
            break
    return item


def get_product(
    db: Session,
    user: User,
    product_id: int,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
    checker: CheckerFactory | None = None,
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
    if checker is not None:
        item = _recheck_stale_price(db, item, ctx, checker)
    if item.best_offer is None:
        return item, ctx.has_budget  # nothing to buy: no score, no reasons
    scores = score_catalog(db, user, ctx, qdrant, embedder)
    return with_score(item, scores), ctx.has_budget