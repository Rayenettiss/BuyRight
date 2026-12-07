"""Keyword search with a price parser (M6-04; rules 9, 13, 14, 19, 20, 28, 30-33).

"phone under 200 DT" becomes a text match ("phone") plus a price filter
(<= 200). Every result carries the user's verdict, computed by the rules (no AI).

Scope: only the shops the user selected (``user_shops``) that are still active.
A user with no selected shop gets no results. Prices, verdicts and price filters
use the cheapest offer in those shops; the score is the one of the whole scored
set (same number as in GET /products).

Text match: every word of the text must appear in the name, brand or category
(accents and case ignored). When Qdrant and the embedder are up, products whose
chunks are close to the text are added too. If they fail, the keyword result is
returned alone.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from qdrant_client import QdrantClient
from qdrant_client import models as qm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models.catalog import Shop
from app.models.profile import Category, user_shops
from app.models.search import SearchHistory, SearchType
from app.models.user import User
from app.schemas.products import ProductSort
from app.services import search_history
from app.services.embedder import Embedder
from app.services.indexer import SEARCH_CANDIDATES, VECTOR_NAME
from app.services.products import (
    RatedProduct,
    build_financial_context,
    load_scored_set,
    rate,
    sort_key,
    with_score,
)
from app.services.query_parser import ParsedQuery, parse_query
from app.verdict.types import Verdict

logger = logging.getLogger("app.search")

#: A product found only by meaning must be at least this close (cosine) to the text.
SEARCH_MIN_SIMILARITY = 0.5

STOPWORDS = frozenset(
    {
        "a", "an", "and", "the", "for", "with", "of", "in", "on", "to", "or",
        "de", "du", "des", "le", "la", "les", "un", "une", "pour", "avec", "et", "en", "au", "aux",
    }
)  # fmt: skip
CURRENCY_TOKENS = frozenset({"dt", "tnd", "dinar", "dinars", "د", "ت"})


@dataclass
class SearchOutcome:
    parsed: ParsedQuery
    items: list[RatedProduct]  # the requested page
    ranked_ids: list[int]  # every match, in the requested order
    total: int
    has_budget: bool


# ── Text matching ────────────────────────────────────────────────────


def fold(text: str) -> str:
    """Lower case without accents."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def tokens_of(text: str | None) -> list[str]:
    """The words that must match: folded, without stopwords and currency words."""
    if not text:
        return []
    words = re.findall(r"[^\W_]+", fold(text))
    return [w for w in dict.fromkeys(words) if w not in STOPWORDS and w not in CURRENCY_TOKENS]


def _haystack(item: RatedProduct) -> str:
    product = item.product
    return fold(" ".join(filter(None, [product.name, product.brand, product.category.name])))


def semantic_similarities(
    qdrant: QdrantClient | None,
    embedder: Embedder | None,
    text: str,
    category_id: int | None,
) -> dict[int, float] | None:
    """``{product_id: best chunk similarity}`` for available products, or ``None``
    when Qdrant or the embedder is missing or fails (the caller keeps keywords only).

    No price filter here: the Qdrant price is a float and counts inactive shops.
    """
    if qdrant is None or embedder is None:
        return None
    must = []
    if category_id is not None:
        must.append(qm.FieldCondition(key="category_id", match=qm.MatchValue(value=category_id)))
    try:
        response = qdrant.query_points(
            settings.qdrant_chunks_collection,
            query=embedder.embed_query(text),
            using=VECTOR_NAME,
            query_filter=qm.Filter(
                must=must,
                must_not=[
                    qm.FieldCondition(key="availability", match=qm.MatchValue(value="unavailable"))
                ],
            ),
            limit=SEARCH_CANDIDATES,
            with_payload=True,
        )
    except Exception as exc:
        logger.warning("Semantic search failed, using keywords only: %s", exc)
        return None
    best: dict[int, float] = {}
    for point in response.points:
        product_id = (point.payload or {}).get("product_id")
        if product_id is not None and point.score > best.get(product_id, float("-inf")):
            best[product_id] = float(point.score)
    return best


def match_text(
    candidates: list[RatedProduct],
    text: str | None,
    category_id: int | None,
    qdrant: QdrantClient | None,
    embedder: Embedder | None,
) -> dict[int, float]:
    """``{product_id: relevance}`` of the candidates that match *text*.

    Keyword hits score 1.0 + similarity, semantic-only hits score their
    similarity. Without text every candidate matches, with relevance 0.
    """
    tokens = tokens_of(text)
    if not tokens:
        return {item.product.id: 0.0 for item in candidates}

    sims = semantic_similarities(qdrant, embedder, text or "", category_id) or {}
    relevance: dict[int, float] = {}
    for item in candidates:
        product_id = item.product.id
        haystack = _haystack(item)
        if all(token in haystack for token in tokens):
            relevance[product_id] = 1.0 + max(sims.get(product_id, 0.0), 0.0)
        elif sims.get(product_id, float("-inf")) >= SEARCH_MIN_SIMILARITY:
            relevance[product_id] = sims[product_id]
    return relevance


# ── Search ───────────────────────────────────────────────────────────


def selected_shop_ids(db: Session, user: User) -> set[int]:
    """The user's selected shops that are active (rule 31)."""
    return set(
        db.scalars(
            select(Shop.id)
            .join(user_shops, user_shops.c.shop_id == Shop.id)
            .where(user_shops.c.user_id == user.id, Shop.is_active.is_(True))
        )
    )


def run_search(
    db: Session,
    user: User,
    *,
    q: str | None = None,
    category_id: int | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    verdicts: list[Verdict] | None = None,
    sort: ProductSort = ProductSort.VERDICT,
    page: int = 1,
    page_size: int = 20,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> SearchOutcome:
    """Runs a search without recording it."""
    q = " ".join(q.split()) if q else None
    if not q and category_id is None:
        raise AppError(422, "SEARCH_QUERY_REQUIRED", "Type something to search for", "q")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise AppError(
            422, "INVALID_PRICE_RANGE", "min_price cannot be above max_price", "min_price"
        )
    if category_id is not None and db.get(Category, category_id) is None:
        raise AppError(422, "CATEGORY_NOT_FOUND", "Category not found", "category_id")

    parsed = parse_query(q) if q else ParsedQuery(text=None)
    low = min_price if min_price is not None else parsed.price_min  # explicit bounds win
    high = max_price if max_price is not None else parsed.price_max

    ctx = build_financial_context(user, today)
    rated_all, scores = load_scored_set(db, user, ctx, qdrant, embedder)

    shops = selected_shop_ids(db, user)
    candidates: list[RatedProduct] = []
    if shops:
        for item in rated_all:
            if category_id is not None and item.product.category_id != category_id:
                continue
            scoped = rate(item.product, ctx, shop_ids=shops)
            if scoped.best_offer is None:
                continue
            price = scoped.best_offer.price
            if (low is not None and price < low) or (high is not None and price > high):
                continue
            candidates.append(with_score(scoped, scores))

    relevance = match_text(candidates, parsed.text, category_id, qdrant, embedder)
    matched = [item for item in candidates if item.product.id in relevance]
    if verdicts:
        wanted = set(verdicts)
        matched = [item for item in matched if item.result.verdict in wanted]

    if sort is ProductSort.RELEVANCE:
        by_verdict = sort_key(ProductSort.VERDICT)
        matched.sort(key=lambda item: (-relevance[item.product.id], *by_verdict(item)))
    else:
        matched.sort(key=sort_key(sort))

    start = (page - 1) * page_size
    return SearchOutcome(
        parsed=parsed,
        items=matched[start : start + page_size],
        ranked_ids=[item.product.id for item in matched],
        total=len(matched),
        has_budget=ctx.has_budget,
    )


def search_and_record(
    db: Session, user: User, **kwargs
) -> tuple[int, SearchOutcome]:
    """Runs a search, then saves it in the history (rule 32) with its full count."""
    outcome = run_search(db, user, **kwargs)
    search_id = search_history.create_search(
        db,
        user,
        type=SearchType.TEXT,
        query=kwargs.get("q"),
        category_id=kwargs.get("category_id"),
    )
    search_history.save_search_results(
        db, search_id, outcome.ranked_ids, total=outcome.total
    )
    return search_id, outcome


def rerun_search(
    db: Session, user: User, search_id: int, **kwargs
) -> tuple[SearchHistory, SearchOutcome]:
    """Runs the stored query of one of the user's searches again, without a new
    history row. Another user's search is reported as missing."""
    search = search_history._owned(db, user, search_id)
    outcome = run_search(
        db, user, q=search.query, category_id=search.category_id, **kwargs
    )
    return search, outcome
