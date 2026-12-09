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
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from qdrant_client import QdrantClient
from qdrant_client import models as qm
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import AppError
from app.models.catalog import Shop
from app.models.jobs import JobStatus
from app.models.profile import Category
from app.models.search import SearchHistory, SearchResult, SearchType
from app.models.user import User
from app.schemas.products import ProductSort
from app.schemas.search import (
    LiveScanRead,
    LiveScanStatus,
    MatchMode,
    MaxPriceSource,
    SearchMode,
)
from app.services import jobs, search_history
from app.services.embedder import Embedder
from app.services.indexer import SEARCH_CANDIDATES, VECTOR_NAME
from app.services.products import (
    RatedProduct,
    build_financial_context,
    load_scored_set,
    rate,
    selected_shop_ids,
    sort_key,
    with_score,
)
from app.services.query_parser import ParsedQuery, parse_query
from app.verdict.types import Verdict

logger = logging.getLogger("app.search")

MIN_WORD_LENGTH = 3  # shorter words are not used as URL keywords by the live read

#: A product found only by meaning must be at least this close (cosine) to the text.
SEARCH_MIN_SIMILARITY = 0.5

STOPWORDS = frozenset(
    {
        "a", "an", "and", "the", "for", "with", "of", "in", "on", "to", "or",
        "de", "du", "des", "le", "la", "les", "un", "une", "pour", "avec", "et", "en", "au", "aux",
    }
)  # fmt: skip
CURRENCY_TOKENS = frozenset({"dt", "tnd", "dinar", "dinars", "د", "ت"})


@dataclass(frozen=True)
class PriceCap:
    amount: Decimal | None
    source: MaxPriceSource


@dataclass
class SearchOutcome:
    parsed: ParsedQuery
    items: list[RatedProduct]  # the requested page
    ranked_ids: list[int]  # every match, in the requested order
    total: int
    has_budget: bool
    shop_ids: list[int] = field(default_factory=list)  # the shops searched
    match: MatchMode = MatchMode.SIMILAR
    min_similarity: float = SEARCH_MIN_SIMILARITY
    mode: SearchMode = SearchMode.EXISTING
    cap: PriceCap = PriceCap(None, MaxPriceSource.NONE)
    explain: SearchExplain = field(default_factory=lambda: SearchExplain())
    # The constraints applied, so a screen can run "the same search" with another amount.
    category_id: int | None = None
    min_price: Decimal | None = None
    include_brands: list[str] = field(default_factory=list)
    exclude_brands: list[str] = field(default_factory=list)
    must_have: list[str] = field(default_factory=list)


@dataclass
class SearchExplain:
    """Why the list is short or not what was asked (rules only, no AI)."""

    read_count: int | None = None  # fresh products considered (mode NEW)
    missing_words: list[str] = field(default_factory=list)  # in no result
    above_cap_count: int = 0  # matching products above the price cap
    above_cap_min_price: Decimal | None = None
    above_cap_max_price: Decimal | None = None
    # Where the fresh products read went (mode NEW). Each product is counted once,
    # in the first reason that drops it; the parts add up to read_count.
    other_category_count: int | None = None  # outside the chosen category
    excluded_by_filters_count: int = 0  # brand, must-have or minimum price
    above_cap_total: int = 0  # every product above the cap, matching or not
    not_close_enough_count: int = 0  # under the cap but too far from the words
    hidden_by_verdict_count: int = 0  # matched, hidden by a verdict filter
    shown_count: int | None = None  # = total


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


_SPEC_UNITS = {"go": "gb", "to": "tb", "mo": "mb"}


def norm_spec(text: str) -> str:
    """Spec text in one spelling: folded, a number joined to its unit, French units
    in English ("16 Go" -> "16gb", "512go" -> "512gb")."""
    folded = fold(text)
    folded = re.sub(r"(\d)\s*(go|to|mo)(?![^\W\d_])", lambda m: m.group(1) + _SPEC_UNITS[m.group(2)], folded)
    folded = re.sub(r"(\d)\s+(gb|tb|mb|hz|mah|kg|w|g)(?![^\W\d_])", r"\1\2", folded)
    return " ".join(re.findall(r"[^\W_]+(?:[.,]\d+)?[^\W_]*", folded))


def _spec_text(product) -> str:
    """The name plus the keys and values of the specifications."""
    parts = [product.name]
    for key, value in (product.specifications or {}).items():
        parts.append(str(key))
        parts.append(" ".join(map(str, value)) if isinstance(value, list | tuple) else str(value))
    return norm_spec(" ".join(parts))


def has_must_have(product, terms: list[str]) -> bool:
    """True when every word of every term appears in the product's name or specs."""
    if not terms:
        return True
    haystack = set(_spec_text(product).split())
    return all(set(norm_spec(term).split()) <= haystack for term in terms if norm_spec(term))


#: Query words too generic to tell products apart (same list as the live reader).
def _generic_words() -> frozenset[str]:
    from scripts.adapters.web_catalog import GENERIC_QUERY_WORDS

    return GENERIC_QUERY_WORDS


def _full_haystack(item: RatedProduct) -> str:
    """Name, brand, category and specifications, folded."""
    return f"{_haystack(item)} {_spec_text(item.product)}"


def explain_words(text: str | None) -> list[str]:
    """The query words (3+ letters, not generic) the results are checked for."""
    generic = _generic_words()
    return [w for w in tokens_of(text) if len(w) >= MIN_WORD_LENGTH and w not in generic]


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
    match: MatchMode = MatchMode.SIMILAR,
    min_similarity: float | None = None,
    partial_words: bool = False,
) -> dict[int, float]:
    """``{product_id: relevance}`` of the candidates that match *text*.

    Keyword hits score 1.0 + similarity, semantic-only hits score their
    similarity. Without text every candidate matches, with relevance 0.

    EXACT keeps keyword hits only (no semantic search at all). SIMILAR also keeps
    products whose similarity is at least *min_similarity*. With *partial_words*
    (a search of freshly read products, whose chunks may not be indexed yet) a
    product holding at least *min_similarity* of the words is kept too, ranked
    by the share of words it holds (below any product with every word).
    """
    tokens = tokens_of(text)
    if not tokens:
        return {item.product.id: 0.0 for item in candidates}
    # Generic words ("programming", "best", "for"...) say nothing about a product:
    # they must not weigh in the all-words check or the partial ratio. When every
    # word is generic, keep them all (never return everything).
    generic = _generic_words()
    tokens = [token for token in tokens if token not in generic] or tokens

    if min_similarity is None:
        min_similarity = SEARCH_MIN_SIMILARITY
    exact = match is MatchMode.EXACT
    sims = {} if exact else (semantic_similarities(qdrant, embedder, text or "", category_id) or {})
    relevance: dict[int, float] = {}
    for item in candidates:
        product_id = item.product.id
        haystack = _haystack(item)
        found = sum(1 for token in tokens if token in haystack)
        if found == len(tokens):
            relevance[product_id] = 1.0 + max(sims.get(product_id, 0.0), 0.0)
            continue
        if exact:
            continue
        best = sims.get(product_id, float("-inf"))
        if partial_words and found:
            best = max(best, found / len(tokens) * 0.99)
        if best >= min_similarity:
            relevance[product_id] = best
    return relevance


# ── Price cap ────────────────────────────────────────────────────────


def spendable_now(user: User, today: date | None = None) -> Decimal | None:
    """What one purchase can cost now (the "spendable_now" of GET
    /me/financial-summary), or None while the user has no budget yet."""
    from app.routers.financial import build_financial_summary
    from app.services.onboarding import verdicts_ready

    if not verdicts_ready(user):
        return None
    try:
        return build_financial_summary(user, today).spendable_now
    except Exception:  # never fail a search because of the cap
        logger.warning("Could not compute spendable_now", exc_info=True)
        return None


def resolve_price_cap(
    user: User,
    *,
    explicit_max: Decimal | None,
    parsed_max: Decimal | None,
    use_spendable: bool,
    today: date | None = None,
) -> PriceCap:
    """The price cap of a search: the user's own (request, or "under 200 DT" in
    the text), else what they can spend now when *use_spendable*, else none."""
    if explicit_max is not None:
        return PriceCap(explicit_max, MaxPriceSource.USER)
    if parsed_max is not None:
        return PriceCap(parsed_max, MaxPriceSource.USER)
    if use_spendable:
        amount = spendable_now(user, today)
        if amount is not None and amount > 0:
            return PriceCap(amount, MaxPriceSource.SPENDABLE_NOW)
    return PriceCap(None, MaxPriceSource.NONE)


def resolve_shop_ids(db: Session, user: User, shop_ids: list[int] | None) -> list[int]:
    """The shops of a search. Chosen ids must be active shops; omitted = the user's."""
    if shop_ids is None:
        return sorted(selected_shop_ids(db, user))
    if not shop_ids:
        raise AppError(422, "NO_SHOP_SELECTED", "Choose at least one shop", "shop_ids")
    unique = list(dict.fromkeys(shop_ids))
    found = set(
        db.scalars(select(Shop.id).where(Shop.id.in_(unique), Shop.is_active.is_(True)))
    )
    if len(found) != len(unique):
        raise AppError(
            422,
            "INVALID_SHOP_IDS",
            "One or more shops do not exist or are inactive",
            "shop_ids",
        )
    return sorted(found)


# ── Search ───────────────────────────────────────────────────────────


def run_search(
    db: Session,
    user: User,
    *,
    q: str | None = None,
    category_id: int | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
    verdicts: list[Verdict] | None = None,
    sort: ProductSort | None = None,
    page: int = 1,
    page_size: int = 20,
    today: date | None = None,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
    shop_ids: list[int] | None = None,
    match: MatchMode = MatchMode.SIMILAR,
    min_similarity: float | None = None,
    mode: SearchMode | None = None,
    price_cap: PriceCap | None = None,
    only_product_ids: set[int] | None = None,
    include_brands: list[str] | None = None,
    exclude_brands: list[str] | None = None,
    must_have: list[str] | None = None,
) -> SearchOutcome:
    """Runs a search without recording it.

    *mode* None is the old search (saved products, no automatic price cap). With a
    mode, a missing max price becomes what the user can spend now. Mode NEW only
    keeps products read within ``scan_fresh_hours`` (what the live read just
    fetched) and ranks them by closeness to the query; *only_product_ids* instead
    freezes the candidates to a saved result list. *price_cap* is a cap already
    decided (a saved search run again).
    """
    q = " ".join(q.split()) if q else None
    if not q and category_id is None:
        raise AppError(422, "SEARCH_QUERY_REQUIRED", "Type something to search for", "q")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise AppError(
            422, "INVALID_PRICE_RANGE", "min_price cannot be above max_price", "min_price"
        )
    if category_id is not None and db.get(Category, category_id) is None:
        raise AppError(422, "CATEGORY_NOT_FOUND", "Category not found", "category_id")
    shops = resolve_shop_ids(db, user, shop_ids)
    if min_similarity is None:
        min_similarity = SEARCH_MIN_SIMILARITY

    parsed = parse_query(q) if q else ParsedQuery(text=None)
    low = min_price if min_price is not None else parsed.price_min  # explicit bounds win
    cap = price_cap or resolve_price_cap(
        user,
        explicit_max=max_price,
        parsed_max=parsed.price_max,
        use_spendable=mode is not None,
        today=today,
    )
    high = cap.amount
    search_mode = mode or SearchMode.EXISTING
    fresh_since = None
    if search_mode is SearchMode.NEW and only_product_ids is None:
        fresh_since = datetime.now(UTC) - timedelta(hours=settings.scan_fresh_hours)

    keep_brands = {fold(b) for b in include_brands or [] if b.strip()}
    drop_brands = {fold(b) for b in exclude_brands or [] if b.strip()}
    spec_terms = [t for t in must_have or [] if t.strip()]

    ctx = build_financial_context(user, today)
    rated_all, scores = load_scored_set(db, user, ctx, qdrant, embedder)

    candidates: list[RatedProduct] = []
    over_cap: set[int] = set()
    read_count = 0
    other_category = 0
    excluded = 0
    for item in rated_all:
        if only_product_ids is not None and item.product.id not in only_product_ids:
            continue
        in_scope = set(shops)
        if fresh_since is not None:
            in_scope = {
                offer.shop_id
                for offer in item.product.offers
                if offer.shop_id in in_scope
                and offer.last_checked_at is not None
                and offer.last_checked_at >= fresh_since
            }
        if not in_scope:
            continue
        if category_id is not None and item.product.category_id != category_id:
            read_count += 1
            other_category += 1
            continue
        brand = fold(item.product.brand or "")
        if (
            (keep_brands and brand not in keep_brands)
            or brand in drop_brands
            or not has_must_have(item.product, spec_terms)
        ):
            read_count += 1
            excluded += 1
            continue
        scoped = rate(item.product, ctx, shop_ids=in_scope)
        if scoped.best_offer is None:
            continue
        price = scoped.best_offer.price
        read_count += 1
        if low is not None and price < low:
            excluded += 1
            continue
        if high is not None and price > high:
            over_cap.add(item.product.id)  # matched with the others, shown only in the notice
        candidates.append(with_score(scoped, scores))

    relevance = match_text(
        candidates,
        parsed.text,
        category_id,
        qdrant,
        embedder,
        match,
        min_similarity,
        partial_words=search_mode is SearchMode.NEW,
    )
    matched_all = [item for item in candidates if item.product.id in relevance]
    matched = [item for item in matched_all if item.product.id not in over_cap]
    explain = _explain(
        parsed.text,
        matched,
        [item for item in matched_all if item.product.id in over_cap],
        read_count if search_mode is SearchMode.NEW else None,
    )
    before_verdicts = len(matched)
    if verdicts:
        wanted = set(verdicts)
        matched = [item for item in matched if item.result.verdict in wanted]
    if search_mode is SearchMode.NEW:
        explain.other_category_count = other_category
        explain.excluded_by_filters_count = excluded
        explain.above_cap_total = len(over_cap)
        explain.hidden_by_verdict_count = before_verdicts - len(matched)
        explain.shown_count = len(matched)
        explain.not_close_enough_count = max(
            0,
            read_count - other_category - excluded - explain.above_cap_count
            - explain.hidden_by_verdict_count - explain.shown_count,
        )

    if sort is None:
        sort = ProductSort.RELEVANCE if search_mode is SearchMode.NEW else ProductSort.VERDICT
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
        shop_ids=shops,
        match=match,
        min_similarity=min_similarity,
        mode=search_mode,
        cap=cap,
        explain=explain,
        category_id=category_id,
        min_price=low,
        include_brands=[b for b in include_brands or [] if b.strip()],
        exclude_brands=[b for b in exclude_brands or [] if b.strip()],
        must_have=spec_terms,
    )


def _explain(
    text: str | None,
    matched: list[RatedProduct],
    above_cap: list[RatedProduct],
    read_count: int | None,
) -> SearchExplain:
    """Query words no result holds, and the products above the price cap that match.

    With missing words, only the above-cap products holding every missing word are
    counted: they are the ones the user was looking for."""
    words = explain_words(text)
    missing = [w for w in words if not any(w in _full_haystack(i) for i in matched)] if words else []
    if missing:
        above_cap = [i for i in above_cap if all(w in _full_haystack(i) for w in missing)]
    prices = [i.best_offer.price for i in above_cap if i.best_offer is not None]
    return SearchExplain(
        read_count=read_count,
        missing_words=missing,
        above_cap_count=len(prices),
        above_cap_min_price=min(prices) if prices else None,
        above_cap_max_price=max(prices) if prices else None,
    )


# ── Live search ──────────────────────────────────────────────────────


def search_words(text: str | None) -> list[str]:
    return [word for word in tokens_of(text) if len(word) >= MIN_WORD_LENGTH]


def live_scan_decision(
    *,
    mode: SearchMode,
    scan_mode: str,
    has_words: bool,
    scannable_shop_ids: list[int],
    running: bool,
) -> LiveScanStatus:
    """Whether a search starts a live read. The first matching rule wins:
    OFF (mode existing, or live reading switched off), UNAVAILABLE (no words or
    no shop with a live reader), BUSY (another live search runs), else STARTED."""
    if mode is not SearchMode.NEW or scan_mode != "live":
        return LiveScanStatus.OFF
    if not has_words or not scannable_shop_ids:
        return LiveScanStatus.UNAVAILABLE
    if running:
        return LiveScanStatus.BUSY
    return LiveScanStatus.STARTED


def scannable_shops(db: Session, shop_ids: list[int]) -> tuple[list[int], list[int]]:
    """(shops to read live, chosen shops left out): a shop needs a live reader
    (an adapter, or the generic reader of a shop added by link); at most ``search_live_max_shops`` are read."""
    from app.services.scan_runner import has_live_reader

    rows = db.execute(select(Shop.id, Shop.slug, Shop.reader).where(Shop.id.in_(shop_ids))).all()
    readers = {sid: (slug, reader) for sid, slug, reader in rows}
    able = [
        sid for sid in sorted(shop_ids) if sid in readers and has_live_reader(*readers[sid])
    ]
    chosen = able[: settings.search_live_max_shops]
    return chosen, [sid for sid in shop_ids if sid not in chosen]


def _filters_dict(
    outcome: SearchOutcome,
    min_price: Decimal | None,
    max_price: Decimal | None,
    include_brands: list[str] | None = None,
    exclude_brands: list[str] | None = None,
    must_have: list[str] | None = None,
) -> dict:
    return {
        "include_brands": list(include_brands or []),
        "exclude_brands": list(exclude_brands or []),
        "must_have": list(must_have or []),
        "min_price": str(min_price) if min_price is not None else None,
        "max_price": str(max_price) if max_price is not None else None,
        "shop_ids": outcome.shop_ids,
        "match": str(outcome.match),
        "min_similarity": outcome.min_similarity,
        "mode": str(outcome.mode),
        "max_price_used": str(outcome.cap.amount) if outcome.cap.amount is not None else None,
        "max_price_source": str(outcome.cap.source),
        "explain": _explain_snapshot(outcome.explain),
    }


def _explain_snapshot(explain: SearchExplain) -> dict:
    """What a frozen rerun cannot recompute (products above the cap are not saved)."""
    return {
        "read_count": explain.read_count,
        "above_cap_count": explain.above_cap_count,
        "above_cap_min_price": str(explain.above_cap_min_price) if explain.above_cap_min_price is not None else None,
        "above_cap_max_price": str(explain.above_cap_max_price) if explain.above_cap_max_price is not None else None,
        "other_category_count": explain.other_category_count,
        "excluded_by_filters_count": explain.excluded_by_filters_count,
        "above_cap_total": explain.above_cap_total,
        "not_close_enough_count": explain.not_close_enough_count,
        "hidden_by_verdict_count": explain.hidden_by_verdict_count,
        "shown_count": explain.shown_count,
    }


def _apply_snapshot(explain: SearchExplain, raw: dict | None) -> None:
    """Puts the counts saved with the search into *explain* (missing words stay live)."""
    if not raw:
        return
    explain.read_count = raw.get("read_count")
    explain.above_cap_count = int(raw.get("above_cap_count") or 0)
    low, high = raw.get("above_cap_min_price"), raw.get("above_cap_max_price")
    explain.above_cap_min_price = Decimal(low) if low is not None else None
    explain.above_cap_max_price = Decimal(high) if high is not None else None
    explain.other_category_count = raw.get("other_category_count")
    explain.excluded_by_filters_count = int(raw.get("excluded_by_filters_count") or 0)
    explain.above_cap_total = int(raw.get("above_cap_total") or 0)
    explain.not_close_enough_count = int(raw.get("not_close_enough_count") or 0)
    explain.hidden_by_verdict_count = int(raw.get("hidden_by_verdict_count") or 0)
    explain.shown_count = raw.get("shown_count")


def _read_filters(search: SearchHistory) -> dict:
    """What a saved search needs to run again (old rows have no filters)."""
    raw = search.filters or {}
    out: dict = {}
    for key in ("include_brands", "exclude_brands", "must_have"):
        if raw.get(key):
            out[key] = [str(x) for x in raw[key]]
    if raw.get("shop_ids"):
        out["shop_ids"] = [int(x) for x in raw["shop_ids"]]
    if raw.get("match"):
        out["match"] = MatchMode(raw["match"])
    if raw.get("min_similarity") is not None:
        out["min_similarity"] = float(raw["min_similarity"])
    if raw.get("mode"):
        out["mode"] = SearchMode(raw["mode"])
    if raw.get("min_price") is not None:
        out["min_price"] = Decimal(raw["min_price"])
    if "max_price_source" in raw:
        used = raw.get("max_price_used")
        out["price_cap"] = PriceCap(
            Decimal(used) if used is not None else None, MaxPriceSource(raw["max_price_source"])
        )
    elif raw.get("max_price") is not None:
        out["max_price"] = Decimal(raw["max_price"])
    return out


def search_and_record(
    db: Session, user: User, **kwargs
) -> tuple[int, SearchOutcome, LiveScanRead]:
    """Runs a search, saves it in the history (rule 32) with its filters and full
    count, and in mode NEW creates the live search job (the caller schedules
    ``run_scan_job`` when ``live.status`` is STARTED)."""
    label = kwargs.pop("label", None)
    outcome = run_search(db, user, **kwargs)
    search_id = search_history.create_search(
        db,
        user,
        type=SearchType.TEXT,
        query=kwargs.get("q"),
        label=label,
        category_id=kwargs.get("category_id"),
        filters=_filters_dict(
            outcome,
            kwargs.get("min_price"),
            kwargs.get("max_price"),
            kwargs.get("include_brands"),
            kwargs.get("exclude_brands"),
            kwargs.get("must_have"),
        ),
    )
    search_history.save_search_results(
        db, search_id, outcome.ranked_ids, total=outcome.total
    )
    live = start_live_scan(db, user, search_id, outcome)
    return search_id, outcome, live


def start_live_scan(
    db: Session, user: User, search_id: int, outcome: SearchOutcome
) -> LiveScanRead:
    """Decides and, if needed, creates the live search job. Never raises: a failure
    leaves the saved-products result with status UNAVAILABLE."""
    words = search_words(outcome.parsed.text)
    try:
        able, left_out = scannable_shops(db, outcome.shop_ids) if outcome.shop_ids else ([], [])
        running = jobs.running_search_job(db, user)
        status = live_scan_decision(
            mode=outcome.mode,
            scan_mode=settings.scan_mode,
            has_words=bool(words),
            scannable_shop_ids=able,
            running=running is not None,
        )
        if status is LiveScanStatus.OFF:
            reason = (
                "Searching the products already saved."
                if outcome.mode is SearchMode.EXISTING
                else "Reading the shops live is switched off. Showing the products already saved."
            )
            return LiveScanRead(status=status, reason=reason)
        if status is LiveScanStatus.UNAVAILABLE:
            reason = (
                "Type at least one word of 3 letters or more to read the shops for."
                if not words
                else "None of the chosen shops can be read live. Showing the products already saved."
            )
            return LiveScanRead(status=status, skipped_shop_ids=left_out, reason=reason)
        if status is LiveScanStatus.BUSY and running is not None:
            return LiveScanRead(
                status=status,
                job_id=running.id,
                shop_ids=[t.shop_id for t in running.shop_tasks],
                reason="Another live search is already running. Follow it or wait for it to end.",
            )
        job_id = jobs.create_search_scan(
            db, user, search_id=search_id, query=" ".join(words), shop_ids=able
        )
        return LiveScanRead(
            status=LiveScanStatus.STARTED,
            job_id=job_id,
            job_status=JobStatus.RUNNING,
            shop_ids=able,
            skipped_shop_ids=left_out,
            reason="Reading the shops for your search.",
        )
    except Exception:
        db.rollback()
        logger.warning("Could not start the live search", exc_info=True)
        return LiveScanRead(
            status=LiveScanStatus.UNAVAILABLE,
            reason="The live read could not start. Showing the products already saved.",
        )


def live_status_of(db: Session, search_id: int) -> LiveScanRead | None:
    """The live read linked to a saved search (the latest job), or None."""
    from app.models.jobs import ScrapeJob

    job = db.scalar(
        select(ScrapeJob)
        .where(ScrapeJob.search_id == search_id)
        .order_by(ScrapeJob.id.desc())
        .limit(1)
    )
    if job is None:
        return None
    db.refresh(job)
    finished = job.status in (JobStatus.COMPLETED, JobStatus.PARTIAL, JobStatus.FAILED)
    return LiveScanRead(
        status=LiveScanStatus.FINISHED if finished else LiveScanStatus.RUNNING,
        job_id=job.id,
        job_status=job.status,
        shop_ids=[t.shop_id for t in job.shop_tasks],
    )


def rerun_search(
    db: Session, user: User, search_id: int, **kwargs
) -> tuple[SearchHistory, SearchOutcome]:
    """Runs the stored query and filters of one of the user's searches again,
    without a new history row. Another user's search is reported as missing.

    A search of fresh products (mode NEW) is frozen to the products it saved, so
    it still opens after they stop being "fresh"."""
    search = search_history._owned(db, user, search_id)
    stored = _read_filters(search)
    if stored.get("mode") is SearchMode.NEW:
        stored["only_product_ids"] = set(
            db.scalars(select(SearchResult.product_id).where(SearchResult.search_id == search.id))
        )
    outcome = run_search(
        db, user, q=search.query, category_id=search.category_id, **{**stored, **kwargs}
    )
    if stored.get("mode") is SearchMode.NEW:
        _apply_snapshot(outcome.explain, (search.filters or {}).get("explain"))
    return search, outcome


def refresh_saved_search(
    db: Session,
    search_id: int,
    *,
    qdrant: QdrantClient | None = None,
    embedder: Embedder | None = None,
) -> None:
    """Rebuilds the stored results of a search after its live read ended. Never raises."""
    try:
        search = db.get(SearchHistory, search_id)
        if search is None:
            return
        user = db.get(User, search.user_id)
        if user is None:
            return
        stored = _read_filters(search)
        outcome = run_search(
            db,
            user,
            q=search.query,
            category_id=search.category_id,
            page_size=search_history.MAX_STORED_RESULTS,
            qdrant=qdrant,
            embedder=embedder,
            **stored,
        )
        search_history.save_search_results(db, search_id, outcome.ranked_ids, total=outcome.total)
        search.filters = {**(search.filters or {}), "explain": _explain_snapshot(outcome.explain)}
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("Could not refresh the results of search %s", search_id, exc_info=True)
