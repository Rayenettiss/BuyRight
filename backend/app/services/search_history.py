"""Search history (M6-05).

The search endpoint (M6-04) records each search with two calls:

    search_id = create_search(db, user, type=SearchType.TEXT, query="laptop under 2000 DT")
    ...
    save_search_results(db, search_id, ranked_product_ids, total=len(all_matches))

``save_search_results`` replaces the stored results, so it can be called after
the instant results and again each time live finds re-rank the list.

The search photo is never stored (tech stack: the photo is dropped after
processing); a photo search keeps only a short text label for the list.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models.catalog import Product, ProductOffer
from app.models.profile import Category
from app.models.search import SearchHistory, SearchResult, SearchType
from app.models.user import User
from app.services.products import best_offer, build_financial_context, rate

# Results kept per search; result_count still counts every product found.
MAX_STORED_RESULTS = 50
LABEL_MAX = 200
QUERY_MAX = 500
PHOTO_FALLBACK_LABEL = "Photo search"


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text or None


def create_search(
    db: Session,
    user: User,
    *,
    type: SearchType = SearchType.TEXT,
    query: str | None = None,
    label: str | None = None,
    category_id: int | None = None,
    filters: dict | None = None,
) -> int:
    """Saves a new search for *user* and returns its id.

    *filters* (JSON-able) are the form filters, kept so the search can be
    reproduced (see models.search.SearchHistory.filters).

    A text search needs a query or a category. The label defaults to the
    query, or to the category name for a category-only search; a photo search
    without a query or label is listed as "Photo search".
    """
    query = _clean(query)
    label = _clean(label)
    category = db.get(Category, category_id) if category_id is not None else None
    if type is SearchType.TEXT and query is None and category is None:
        raise AppError(
            422, "SEARCH_QUERY_REQUIRED", "A text search needs a query or a category", "query"
        )

    if label is None:
        label = query or (category.name if category else PHOTO_FALLBACK_LABEL)

    search = SearchHistory(
        user_id=user.id,
        type=type,
        query=query[:QUERY_MAX] if query else None,
        label=label[:LABEL_MAX],
        category_id=category_id,
        filters=filters,
        result_count=0,
    )
    db.add(search)
    db.commit()
    return search.id


def save_search_results(
    db: Session,
    search_id: int,
    ranked_product_ids: list[int],
    *,
    total: int | None = None,
) -> None:
    """Replaces the results of a search with *ranked_product_ids*, best first.

    *total* is how many products the search found in all (defaults to the
    length of the list). Only the first MAX_STORED_RESULTS are stored, each
    with the price of its best offer right now. Duplicates and unknown
    product ids are ignored.
    """
    search = db.get(SearchHistory, search_id)
    if search is None:
        raise AppError(404, "SEARCH_NOT_FOUND", "Search not found")

    unique_ids = list(dict.fromkeys(ranked_product_ids))
    kept_ids = unique_ids[:MAX_STORED_RESULTS]
    products = {
        product.id: product
        for product in db.scalars(
            select(Product)
            .where(Product.id.in_(kept_ids))
            .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
        ).all()
    } if kept_ids else {}

    db.execute(delete(SearchResult).where(SearchResult.search_id == search_id))
    rank = 0
    for product_id in kept_ids:
        product = products.get(product_id)
        if product is None:
            continue
        rank += 1
        offer = best_offer(product)
        db.add(
            SearchResult(
                search_id=search_id,
                product_id=product_id,
                rank=rank,
                price_at_search=offer.price if offer else None,
            )
        )

    search.result_count = max(total if total is not None else len(unique_ids), rank)
    db.commit()
    db.expire(search, ["results"])


# ── Reading and deleting (the user's own searches only) ──────────────


def list_searches(
    db: Session, user: User, *, page: int = 1, page_size: int = 20
) -> tuple[list[SearchHistory], int]:
    """The user's searches, newest first, and their total."""
    total = db.scalar(
        select(func.count()).select_from(SearchHistory).where(SearchHistory.user_id == user.id)
    ) or 0
    items = db.scalars(
        select(SearchHistory)
        .where(SearchHistory.user_id == user.id)
        .order_by(SearchHistory.created_at.desc(), SearchHistory.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(items), total


def _owned(db: Session, user: User, search_id: int) -> SearchHistory:
    search = db.scalar(
        select(SearchHistory).where(
            SearchHistory.id == search_id, SearchHistory.user_id == user.id
        )
    )
    if search is None:
        # Another user's search is reported as missing, not forbidden.
        raise AppError(404, "SEARCH_NOT_FOUND", "Search not found")
    return search


def get_search(db: Session, user: User, search_id: int, today: date | None = None):
    """A past search with its stored results, each with today's verdict.

    Returns (search, [(SearchResult, RatedProduct)], has_budget).
    """
    search = _owned(db, user, search_id)
    results = db.scalars(
        select(SearchResult)
        .where(SearchResult.search_id == search.id)
        .order_by(SearchResult.rank)
        .options(
            selectinload(SearchResult.product)
            .selectinload(Product.offers)
            .selectinload(ProductOffer.shop)
        )
    ).all()
    ctx = build_financial_context(user, today)
    rated = [(result, rate(result.product, ctx)) for result in results]
    return search, rated, ctx.has_budget


def delete_search(db: Session, user: User, search_id: int) -> None:
    search = _owned(db, user, search_id)
    db.delete(search)
    db.commit()


def clear_history(db: Session, user: User) -> int:
    """Deletes every search of the user; returns how many were deleted."""
    result = db.execute(delete(SearchHistory).where(SearchHistory.user_id == user.id))
    db.commit()
    return result.rowcount or 0
