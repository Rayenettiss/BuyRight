"""Runs the tasks of a scan job: the selected shops are read at the same time.

Each shop runs in its own thread with its own database session and keeps its
own pace (robots.txt crawl delay), so the scan takes about as long as the
slowest shop instead of the sum of all of them.

For each shop: try a live read with the shop adapter and save what it returns; if
that fails (network, robots.txt, a blocked page, nothing found), use the products
already saved for that shop and say so on the task; if there are none, the task
fails. The job ends completed, partial or failed (see jobs._maybe_finalize_job).
"""

import importlib
import logging
import math
import queue
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, InvalidRequestError
from sqlalchemy.orm import Session, selectinload

from app.core.config import DEFAULT_SCAN_SHOP_SECONDS, settings
from app.core.db import SessionLocal
from app.core.embedding import get_embedder
from app.core.qdrant import get_qdrant
from app.models.catalog import Product, ProductOffer, Shop
from app.models.enums import ShopReader
from app.models.jobs import JobKind, JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.services.indexer import index_products
from app.services.jobs import (
    complete_shop_task,
    fail_shop_task,
    finalize_job,
    is_saved_fallback,
    start_shop_task,
)
from app.services.scan_events import hub

log = logging.getLogger("app")

UNAVAILABLE = "unavailable"

# Shop slug -> (module, class) of the adapter in backend/scripts/adapters.
ADAPTERS: dict[str, tuple[str, str]] = {
    "tunisianet": ("scripts.adapters.tunisianet", "TunisianetAdapter"),
    "spacenet": ("scripts.adapters.spacenet", "SpaceNetAdapter"),
    "electro-tounes": ("scripts.adapters.electro_tounes", "ElectroTounesAdapter"),
}


def has_live_reader(slug: str, reader: ShopReader | str) -> bool:
    """A shop can be read live when a user added it (generic reader) or it has an adapter."""
    return reader == ShopReader.WEB_CATALOG or slug in ADAPTERS


@dataclass(frozen=True)
class ScanOptions:
    """What a live read of one shop should fetch."""

    max_products: int = 40
    time_budget: float | None = None
    prefer_keywords: tuple[str, ...] = ()
    skip_urls: frozenset[str] = field(default_factory=frozenset)
    #: Called by the adapter as it reads: ("plan", n), ("product", (product, offer
    #: or None)), ("skipped", (url, reason)), ("stopped", reason). The runner uses
    #: it to save each product as soon as it is read.
    on_progress: Callable[[str, object], None] | None = None
    #: How the shop is read (ShopReader) and where, for shops added by link.
    reader: str = ShopReader.BUILTIN
    base_url: str | None = None
    #: The text of a live search (empty for a first scan or a preload).
    search_query: str = ""

#: Index the products read so far every this many products or seconds.
INDEX_EVERY_PRODUCTS = 8
INDEX_EVERY_SECONDS = 10.0


AdapterFactory = Callable[[str, ScanOptions], AbstractContextManager]

#: The seed may have renamed a category (seed_catalog.CATEGORY_ALIASES).
_CATEGORY_ALIASES = {"smartphones": "phones", "phones": "smartphones"}

_STOPWORDS = {"pour", "avec", "sans", "the", "and", "for", "with", "une", "des", "les", "plus"}


def default_adapter_factory(slug: str, options: ScanOptions | None = None) -> AbstractContextManager:
    """The live adapter of a shop (raises LookupError when the shop has none)."""
    options = options or ScanOptions()
    if options.reader == ShopReader.WEB_CATALOG and options.base_url:
        # A shop a user added: the generic reader, every request behind the SSRF
        # guard. Checked first, so such a shop is never read unguarded.
        from app.core.safe_http import GuardedTransport
        from scripts.adapters.web_catalog import WebCatalogAdapter

        return WebCatalogAdapter(
            shop_slug=slug,
            base_url=options.base_url,
            transport=GuardedTransport(),
            max_pages=options.max_products,
            time_budget=options.time_budget,
            prefer_keywords=options.prefer_keywords,
            skip_urls=options.skip_urls,
            on_progress=options.on_progress,
            search_query=options.search_query,
            max_retry_after=10.0,
        )
    if slug not in ADAPTERS:
        raise LookupError(f"No live adapter for {slug}")
    module_name, class_name = ADAPTERS[slug]
    adapter_class = getattr(importlib.import_module(module_name), class_name)
    return adapter_class(
        max_pages=options.max_products,
        time_budget=options.time_budget,
        prefer_keywords=options.prefer_keywords,
        skip_urls=options.skip_urls,
        on_progress=options.on_progress,
        search_query=options.search_query,
    )


def _safe_scan_shop_seconds() -> float:
    """Return the configured positive timeout, falling back to the config default."""
    if isinstance(settings.scan_shop_seconds, bool):
        return DEFAULT_SCAN_SHOP_SECONDS
    try:
        seconds = float(settings.scan_shop_seconds)
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_SCAN_SHOP_SECONDS
    return seconds if math.isfinite(seconds) and seconds > 0 else DEFAULT_SCAN_SHOP_SECONDS


def interest_keywords(category_names: list[str], wanted_labels: list[str]) -> tuple[str, ...]:
    """Words a product URL of interest would contain, in the shops' French and English.

    A category gives the plain words of its pattern in web_catalog.CATEGORY_PATTERNS
    ("Laptops" -> "pc portable", "laptop", ...); a wanted product gives its own words.
    """
    from scripts.adapters.web_catalog import CATEGORY_PATTERNS

    words: list[str] = []
    wanted_categories = {name.casefold() for name in category_names}
    for pattern, category in CATEGORY_PATTERNS:
        if category.casefold() in wanted_categories:
            for part in pattern.split("|"):
                plain = part.replace("\\b", "").replace("[- ]", " ").replace("?", "")
                if re.fullmatch(r"[a-z ]{3,}", plain):
                    words.append(plain.strip())
    for label in wanted_labels:
        for word in re.findall(r"[a-z0-9]{3,}", label.casefold()):
            if word not in _STOPWORDS:
                words.append(word)
    return tuple(dict.fromkeys(words))


def scan_options(db: Session, user_id: int, shop_id: int) -> ScanOptions:
    """Options from settings, the user's interests and what was read recently."""
    from app.models.user import User

    user = db.get(User, user_id)
    keywords = ()
    if user is not None:
        keywords = interest_keywords(
            [c.name for c in user.categories], [w.label for w in user.wanted_products]
        )
    fresh_hours = max(0.0, float(settings.scan_fresh_hours))
    fresh_since = datetime.now(UTC) - timedelta(hours=fresh_hours)
    fresh = db.scalars(
        select(ProductOffer.product_url).where(
            ProductOffer.shop_id == shop_id,
            ProductOffer.last_checked_at >= fresh_since,
        )
    ).all()
    max_products = max(1, int(settings.scan_max_products))
    time_budget = _safe_scan_shop_seconds()
    return ScanOptions(
        max_products=max_products,
        time_budget=time_budget,
        prefer_keywords=keywords,
        skip_urls=frozenset(fresh),
    )


def search_scan_options(db: Session, job: ScrapeJob, shop_id: int) -> ScanOptions:
    """Options of a live search: the words of the query rank the shop's product
    URLs, and the read is small (a few pages, a short time budget)."""
    from app.services.search import MIN_WORD_LENGTH, tokens_of

    fresh_since = datetime.now(UTC) - timedelta(hours=settings.scan_fresh_hours)
    fresh = db.scalars(
        select(ProductOffer.product_url).where(
            ProductOffer.shop_id == shop_id,
            ProductOffer.last_checked_at >= fresh_since,
        )
    ).all()
    return ScanOptions(
        max_products=settings.search_live_max_products,
        time_budget=settings.search_live_shop_seconds,
        prefer_keywords=tuple(w for w in tokens_of(job.query) if len(w) >= MIN_WORD_LENGTH),
        skip_urls=frozenset(fresh),
        search_query=job.query or "",
    )


def _category_ids(db: Session) -> dict[str, int]:
    return {c.name.casefold(): c.id for c in db.scalars(select(Category))}


def _upsert_product(db: Session, categories: dict[str, int], item) -> Product | None:
    """Upsert one product (no flush). None when its category is not in the catalog."""
    name = item.category.casefold()
    category_id = (
        categories.get(name)
        or categories.get(_CATEGORY_ALIASES.get(name, ""))
        or categories.get("accessories")
    )
    if category_id is None:
        return None
    product = db.scalar(select(Product).where(Product.catalog_key == item.source_key))
    if product is None:
        product = Product(catalog_key=item.source_key)
        db.add(product)
    product.name = item.name
    product.brand = item.brand
    product.description = item.description
    product.category_id = category_id
    product.specifications = item.specifications
    product.image_url = item.image_url
    return product


def _upsert_offer(
    db: Session, shop: Shop, product: Product, item, checked_at: datetime
) -> bool:
    """Upsert one offer of the shop (no flush). False when it is another shop's."""
    if item.shop_slug != shop.slug:
        return False
    offer = db.scalar(
        select(ProductOffer).where(
            ProductOffer.shop_id == shop.id, ProductOffer.external_id == item.external_id
        )
    )
    if offer is None:
        offer = ProductOffer(shop_id=shop.id, external_id=item.external_id)
        db.add(offer)
    offer.product = product
    offer.price = item.price
    offer.currency = item.currency
    offer.product_url = item.product_url
    offer.availability = item.availability
    offer.last_checked_at = checked_at
    return True


def _save_collected(
    db: Session, shop: Shop, products: list, offers: list, already_saved: set[str] = frozenset()
) -> tuple[int, list[int]]:
    """save_collected, also returning the ids of the products saved.

    Offers whose external id is in ``already_saved`` (saved as they were read) are
    counted but not written again: their ``last_checked_at`` keeps the moment each
    one was read, which is what ``sort=newest`` orders by."""
    categories = _category_ids(db)
    saved_products: dict[str, Product] = {}
    for item in products:
        product = _upsert_product(db, categories, item)
        if product is not None:
            saved_products[item.source_key] = product
    db.flush()

    checked_at = datetime.now(UTC)
    saved = 0
    for item in offers:
        product = saved_products.get(item.product_key)
        if product is None:
            continue
        if item.shop_slug == shop.slug and item.external_id in already_saved:
            saved += 1
        elif _upsert_offer(db, shop, product, item, checked_at):
            saved += 1
    db.flush()
    return saved, [p.id for p in saved_products.values()]


def save_collected_ids(
    db: Session, shop: Shop, products: list, offers: list
) -> tuple[int, list[int]]:
    """save_collected, also returning the ids of the products saved (for indexing)."""
    return _save_collected(db, shop, products, offers)


def save_collected(db: Session, shop: Shop, products: list, offers: list) -> int:
    """Upsert what a live read returned; flush, no commit. Returns the offers saved.

    A product whose category is not in the catalog is skipped with its offers.
    Offers the read did not reach are left alone (a scan reads only a few pages).
    """
    return _save_collected(db, shop, products, offers)[0]


class _LiveIndexer:
    """Indexes the products a scan saved, in batches, off the scan's path. Never raises.

    In the background mode (default) the batches go to a queue read by one daemon
    thread, with its own database session: the scan never waits for the embedding
    model to load or for embedding. The run may end before indexing does (the CLI
    ``index_catalog`` catches up with anything missed). Without ``background`` the
    batch is indexed at once with the caller's session (tests).

    The embedder and Qdrant are looked up on first use (injectable for tests). If
    either is missing or indexing fails once, one warning is logged and indexing
    stops for the rest of the run: a scan never fails because of it.
    """

    def __init__(
        self,
        embedder_factory: Callable[[], object] | None = None,
        qdrant_factory: Callable[[], object] | None = None,
        session_factory: Callable[[], Session] | None = None,
        background: bool = True,
    ) -> None:
        self._embedder_factory = embedder_factory or get_embedder
        self._qdrant_factory = qdrant_factory or get_qdrant
        self._session_factory = session_factory or SessionLocal
        self._background = background
        self._disabled = False
        self._pending: dict[int, None] = {}
        self._last = time.monotonic()
        self._queue: queue.Queue[list[int] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        # Shops are read in parallel threads that share this indexer.
        self._lock = threading.Lock()

    def add(self, product_ids) -> None:
        if not self._disabled:
            with self._lock:
                self._pending.update(dict.fromkeys(product_ids))

    def due(self) -> bool:
        with self._lock:
            return bool(self._pending) and (
                len(self._pending) >= INDEX_EVERY_PRODUCTS
                or time.monotonic() - self._last >= INDEX_EVERY_SECONDS
            )

    def flush(self, db: Session) -> None:
        """Hand the pending products over for indexing (they must be committed)."""
        with self._lock:
            ids = list(self._pending)
            self._pending.clear()
            self._last = time.monotonic()
            if ids and not self._disabled and self._background and self._thread is None:
                self._thread = threading.Thread(
                    target=self._work, name="scan-indexer", daemon=True
                )
                self._thread.start()
        if not ids or self._disabled:
            return
        if not self._background:
            self._index(db, ids)
            return
        self._queue.put(ids)

    def close(self) -> None:
        """No more batches: the worker stops once it has indexed the ones queued."""
        if self._thread is not None:
            self._queue.put(None)

    def _work(self) -> None:
        while (ids := self._queue.get()) is not None:
            if self._disabled:
                continue
            db: Session | None = None
            try:
                db = self._session_factory()
                self._index(db, ids)
            except Exception as exc:
                self._stop(exc)
            finally:
                if db is not None:
                    db.close()

    def _index(self, db: Session, ids: list[int]) -> None:
        try:
            embedder = self._embedder_factory()
            if embedder is None:
                raise RuntimeError("no embedding model")
            index_products(db, self._qdrant_factory(), embedder, ids)
            db.commit()
        except Exception as exc:
            db.rollback()
            self._stop(exc)

    def _stop(self, exc: Exception) -> None:
        if not self._disabled:
            self._disabled = True
            log.warning("Live indexing stopped, products stay saved: %s", _short(exc))


class _LiveSaver:
    """The adapter's on_progress: saves each product read, as soon as it is read."""

    def __init__(self, db: Session, shop: Shop, task: ShopTask, indexer: _LiveIndexer) -> None:
        self.db, self.shop, self.indexer = db, shop, indexer
        self.task = task
        self.job_id, self.task_id = task.job_id, task.id
        self.offers: set[str] = set()  # external ids saved in this run
        self._categories: dict[str, int] | None = None
        self._category_names: dict[int, str] = {}

    def __call__(self, kind: str, detail: object) -> None:
        if kind == "plan":
            hub.task_plan(self.job_id, self.task_id, int(detail))  # type: ignore[call-overload]
        elif kind == "skipped":
            hub.task_page(self.job_id, self.task_id)
        elif kind == "product":
            try:
                try:
                    self._save(*detail)  # type: ignore[misc]
                except IntegrityError:
                    # Another shop's thread saved the same product a moment ago:
                    # it exists now, so the second try updates it.
                    self.db.rollback()
                    self._save(*detail)  # type: ignore[misc]
            except Exception as exc:  # one bad product must not stop the read
                self.db.rollback()
                log.warning(
                    "Could not save a product of %s as it was read: %s", self.shop.slug, _short(exc)
                )
                hub.task_page(self.job_id, self.task_id)

    def _save(self, item, offer) -> None:
        db = self.db
        if self._categories is None:
            self._categories = _category_ids(db)
            self._category_names = {c.id: c.name for c in db.scalars(select(Category))}
        product = _upsert_product(db, self._categories, item)
        if product is None:
            hub.task_page(self.job_id, self.task_id)
            return
        db.flush()
        if offer is not None and _upsert_offer(db, self.shop, product, offer, datetime.now(UTC)):
            self.offers.add(offer.external_id)
        self.task.products_found = len(self.offers)
        event = {
            "type": "product",
            "task_id": self.task_id,
            "shop_name": self.shop.name,
            "product_id": product.id,
            "name": product.name,
            "price": str(offer.price) if offer is not None else None,
            "currency": offer.currency if offer is not None else None,
            "image_url": product.image_url,
            "category": self._category_names.get(product.category_id),
        }
        db.commit()
        hub.publish(self.job_id, event)
        hub.task_page(self.job_id, self.task_id, len(self.offers))
        self.indexer.add([product.id])
        if self.indexer.due():
            self.indexer.flush(db)


def _fresh_offer_count(db: Session, shop_id: int) -> int:
    """Available offers of the shop read within the fresh window."""
    fresh_since = datetime.now(UTC) - timedelta(hours=settings.scan_fresh_hours)
    return (
        db.scalar(
            select(func.count())
            .select_from(ProductOffer)
            .where(
                ProductOffer.shop_id == shop_id,
                ProductOffer.availability != UNAVAILABLE,
                ProductOffer.last_checked_at >= fresh_since,
            )
        )
        or 0
    )


def saved_offer_count(db: Session, shop_id: int) -> int:
    """Offers of the shop that are not marked unavailable."""
    return _saved_offer_count(db, shop_id)


def _saved_offer_count(db: Session, shop_id: int) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(ProductOffer)
            .where(ProductOffer.shop_id == shop_id, ProductOffer.availability != UNAVAILABLE)
        )
        or 0
    )


def _short(exc: Exception) -> str:
    text = " ".join(str(exc).split()) or exc.__class__.__name__
    return text[:140]


def _run_task(
    db: Session, task: ShopTask, adapter_factory: AdapterFactory, indexer: _LiveIndexer
) -> None:
    shop = task.shop
    start_shop_task(db, task.id)
    db.commit()
    is_search = task.job.kind is JobKind.SEARCH
    hub.task_started(
        task.job_id,
        task.id,
        settings.search_live_shop_seconds if is_search else _safe_scan_shop_seconds(),
    )

    reason = "live scan is switched off"
    if settings.scan_mode == "live":
        try:
            options = (
                search_scan_options(db, task.job, shop.id)
                if is_search
                else scan_options(db, task.job.user_id, shop.id)
            )
            live = _LiveSaver(db, shop, task, indexer)
            with adapter_factory(
                shop.slug,
                replace(options, on_progress=live, reader=shop.reader, base_url=shop.base_url),
            ) as adapter:
                products, offers = adapter.products(), adapter.offers()
            # Saving again what the events already saved changes nothing (upserts);
            # an adapter that sends no events is saved here.
            try:
                saved, product_ids = _save_collected(db, shop, products, offers, live.offers)
            except IntegrityError:  # a product another shop saved at the same time
                db.rollback()
                saved, product_ids = _save_collected(db, shop, products, offers, live.offers)
            db.commit()  # saved for good before indexing, which may roll back
            indexer.add(product_ids)
            indexer.flush(db)
            # Pages skipped because they were read recently still count.
            found = max(saved, len(live.offers), _fresh_offer_count(db, shop.id))
            if found > 0:
                complete_shop_task(db, task.id, products_found=found)
                db.commit()
                return
            reason = "the shop returned no products"
        except Exception as exc:  # network, robots.txt, parsing: all end in the fallback
            db.rollback()
            reason = _short(exc)
            log.warning("Live scan of %s failed: %s", shop.slug, reason)
            indexer.flush(db)  # what was read before the failure is already saved

    saved_count = _saved_offer_count(db, shop.id)
    if saved_count > 0:
        task = complete_shop_task(db, task.id, products_found=saved_count)
        if settings.scan_mode == "live":
            task.error_message = f"Live scan unavailable ({reason}). Showing the products already saved."
        else:
            task.error_message = f"Live scan disabled ({reason}). Showing the products already saved."
    else:
        fail_shop_task(db, task.id, error_message=f"Could not read this shop ({reason}).")
    db.commit()


def _run_one(
    db: Session, job_id: int, task: ShopTask, adapter_factory: AdapterFactory, indexer: _LiveIndexer
) -> None:
    """One shop of the job, start to finish, then its events."""
    try:
        _run_task(db, task, adapter_factory, indexer)
    except Exception:
        db.rollback()
        log.exception("Scan task %s crashed", task.id)
        fail_shop_task(db, task.id, error_message="Something went wrong while reading this shop.")
        db.commit()
    try:
        db.refresh(task)
    except InvalidRequestError:
        # The user deleted their account while the scan ran: the rows are gone.
        log.warning("Scan task %s vanished (account deleted?), stopping", task.id)
        db.rollback()
        return
    hub.task_finished(
        job_id,
        task.id,
        str(task.status),
        task.products_found,
        source="saved" if is_saved_fallback(task) else "live",
    )
    job = db.get(ScrapeJob, job_id)
    if job is not None:
        db.refresh(job)
        hub.publish_job(job_id, str(job.status))


def _run_in_thread(
    session_factory: Callable[[], Session],
    job_id: int,
    task_id: int,
    adapter_factory: AdapterFactory,
    indexer: _LiveIndexer,
) -> None:
    db = session_factory()
    try:
        task = db.scalar(
            select(ShopTask).where(ShopTask.id == task_id).options(selectinload(ShopTask.shop))
        )
        if task is not None:
            _run_one(db, job_id, task, adapter_factory, indexer)
    except Exception:
        log.exception("Scan task %s crashed outside its run", task_id)
    finally:
        db.close()


def _refresh_search(
    db: Session,
    job: ScrapeJob,
    embedder_factory: Callable[[], object] | None,
    qdrant_factory: Callable[[], object] | None,
) -> None:
    """Re-ranks the saved search with what the live read found. Never raises."""
    from app.services import search as search_service

    try:
        qdrant = (qdrant_factory or get_qdrant)()
        embedder = (embedder_factory or get_embedder)()
    except Exception as exc:
        log.warning("Search refresh without semantic matching: %s", _short(exc))
        qdrant = embedder = None
    search_service.refresh_saved_search(db, job.search_id, qdrant=qdrant, embedder=embedder)


def run_scan_job(
    job_id: int,
    *,
    session: Session | None = None,
    adapter_factory: AdapterFactory = default_adapter_factory,
    embedder_factory: Callable[[], object] | None = None,
    qdrant_factory: Callable[[], object] | None = None,
    index_session_factory: Callable[[], Session] | None = None,
    index_in_background: bool = True,
    task_session_factory: Callable[[], Session] | None = None,
) -> None:
    """Process every pending task of a job. Meant for a FastAPI background task.

    The shops run in parallel, each in a thread with a session from
    ``task_session_factory`` (default: a new session per shop). When the caller
    passes its own ``session`` and no factory (tests in one transaction), the
    shops run one after the other in that session.
    """
    owns_session = session is None
    db = session or SessionLocal()
    if task_session_factory is None and owns_session:
        task_session_factory = SessionLocal
    indexer = _LiveIndexer(
        embedder_factory, qdrant_factory, index_session_factory, index_in_background
    )
    try:
        job = db.scalar(
            select(ScrapeJob)
            .where(ScrapeJob.id == job_id)
            .options(selectinload(ScrapeJob.shop_tasks).selectinload(ShopTask.shop))
        )
        if job is None:
            return
        hub.begin_job(
            job.id, [(t.id, t.shop_id, t.shop.name, str(t.status)) for t in job.shop_tasks]
        )
        pending = [t for t in job.shop_tasks if t.status == ShopTaskStatus.PENDING]
        if task_session_factory is not None and len(pending) > 1:
            workers = max(1, min(len(pending), settings.scan_parallel_shops))
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="scan-shop") as pool:
                futures = [
                    pool.submit(
                        _run_in_thread,
                        task_session_factory,
                        job.id,
                        task.id,
                        adapter_factory,
                        indexer,
                    )
                    for task in pending
                ]
                for future in futures:
                    future.result()
            # Shops finishing at the same moment may each have seen the other
            # still running: settle the job once everything is done.
            db.expire_all()
            finalize_job(db, job.id)
            db.commit()
        else:
            for task in pending:
                _run_one(db, job.id, task, adapter_factory, indexer)
        try:
            db.refresh(job)
        except InvalidRequestError:
            log.warning("Scan job %s vanished (account deleted?), stopping", job.id)
            db.rollback()
            hub.forget_job(job_id)
            return
        if job.kind is JobKind.SEARCH and job.search_id:
            _refresh_search(db, job, embedder_factory, qdrant_factory)
        if job.status in (JobStatus.COMPLETED, JobStatus.PARTIAL, JobStatus.FAILED):
            hub.finish_job(job.id, str(job.status), job.total_products)
        else:
            hub.forget_job(job.id)
    finally:
        indexer.close()
        if owns_session:
            db.close()
