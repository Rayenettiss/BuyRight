"""Runs the tasks of a scan job, one selected shop after the other.

For each shop: try a live read with the shop adapter and save what it returns; if
that fails (network, robots.txt, a blocked page, nothing found), use the products
already saved for that shop and say so on the task; if there are none, the task
fails. The job ends completed, partial or failed (see jobs._maybe_finalize_job).
"""

import importlib
import logging
import re
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.catalog import Product, ProductOffer, Shop
from app.models.jobs import ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.services.jobs import complete_shop_task, fail_shop_task, start_shop_task

log = logging.getLogger("app")

UNAVAILABLE = "unavailable"

# Shop slug -> (module, class) of the adapter in backend/scripts/adapters.
ADAPTERS: dict[str, tuple[str, str]] = {
    "tunisianet": ("scripts.adapters.tunisianet", "TunisianetAdapter"),
    "spacenet": ("scripts.adapters.spacenet", "SpaceNetAdapter"),
    "electro-tounes": ("scripts.adapters.electro_tounes", "ElectroTounesAdapter"),
}

@dataclass(frozen=True)
class ScanOptions:
    """What a live read of one shop should fetch."""

    max_products: int = 40
    time_budget: float | None = None
    prefer_keywords: tuple[str, ...] = ()
    skip_urls: frozenset[str] = field(default_factory=frozenset)


AdapterFactory = Callable[[str, ScanOptions], AbstractContextManager]

#: The seed may have renamed a category (seed_catalog.CATEGORY_ALIASES).
_CATEGORY_ALIASES = {"smartphones": "phones", "phones": "smartphones"}

_STOPWORDS = {"pour", "avec", "sans", "the", "and", "for", "with", "une", "des", "les", "plus"}


def default_adapter_factory(slug: str, options: ScanOptions | None = None) -> AbstractContextManager:
    """The live adapter of a shop (raises LookupError when the shop has none)."""
    if slug not in ADAPTERS:
        raise LookupError(f"No live adapter for {slug}")
    options = options or ScanOptions()
    module_name, class_name = ADAPTERS[slug]
    adapter_class = getattr(importlib.import_module(module_name), class_name)
    return adapter_class(
        max_pages=options.max_products,
        time_budget=options.time_budget,
        prefer_keywords=options.prefer_keywords,
        skip_urls=options.skip_urls,
    )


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
    fresh_since = datetime.now(UTC) - timedelta(hours=settings.scan_fresh_hours)
    fresh = db.scalars(
        select(ProductOffer.product_url).where(
            ProductOffer.shop_id == shop_id,
            ProductOffer.last_checked_at >= fresh_since,
        )
    ).all()
    return ScanOptions(
        max_products=settings.scan_max_products,
        time_budget=settings.scan_shop_seconds,
        prefer_keywords=keywords,
        skip_urls=frozenset(fresh),
    )


def save_collected(db: Session, shop: Shop, products: list, offers: list) -> int:
    """Upsert what a live read returned; flush, no commit. Returns the offers saved.

    A product whose category is not in the catalog is skipped with its offers.
    Offers the read did not reach are left alone (a scan reads only a few pages).
    """
    categories = {c.name.casefold(): c.id for c in db.scalars(select(Category))}
    fallback_category = categories.get("accessories")
    saved_products: dict[str, Product] = {}
    for item in products:
        name = item.category.casefold()
        category_id = categories.get(name) or categories.get(_CATEGORY_ALIASES.get(name, "")) or fallback_category
        if category_id is None:
            continue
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
        saved_products[item.source_key] = product
    db.flush()

    checked_at = datetime.now(UTC)
    saved = 0
    for item in offers:
        product = saved_products.get(item.product_key)
        if product is None or item.shop_slug != shop.slug:
            continue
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
        saved += 1
    db.flush()
    return saved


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


def _run_task(db: Session, task: ShopTask, adapter_factory: AdapterFactory) -> None:
    shop = task.shop
    start_shop_task(db, task.id)
    db.commit()

    reason = "live scan is switched off"
    if settings.scan_mode == "live":
        try:
            options = scan_options(db, task.job.user_id, shop.id)
            with adapter_factory(shop.slug, options) as adapter:
                products, offers = adapter.products(), adapter.offers()
            saved = save_collected(db, shop, products, offers)
            # Pages skipped because they were read recently still count.
            found = max(saved, _fresh_offer_count(db, shop.id))
            if found > 0:
                complete_shop_task(db, task.id, products_found=found)
                db.commit()
                return
            reason = "the shop returned no products"
        except Exception as exc:  # network, robots.txt, parsing: all end in the fallback
            db.rollback()
            reason = _short(exc)
            log.warning("Live scan of %s failed: %s", shop.slug, reason)

    saved_count = _saved_offer_count(db, shop.id)
    if saved_count > 0:
        task = complete_shop_task(db, task.id, products_found=saved_count)
        task.error_message = f"Live scan unavailable ({reason}). Showing the products already saved."
    else:
        fail_shop_task(db, task.id, error_message=f"Could not read this shop ({reason}).")
    db.commit()


def run_scan_job(
    job_id: int,
    *,
    session: Session | None = None,
    adapter_factory: AdapterFactory = default_adapter_factory,
) -> None:
    """Process every pending task of a job. Meant for a FastAPI background task."""
    owns_session = session is None
    db = session or SessionLocal()
    try:
        job = db.scalar(
            select(ScrapeJob)
            .where(ScrapeJob.id == job_id)
            .options(selectinload(ScrapeJob.shop_tasks).selectinload(ShopTask.shop))
        )
        if job is None:
            return
        for task in job.shop_tasks:
            if task.status != ShopTaskStatus.PENDING:
                continue
            try:
                _run_task(db, task, adapter_factory)
            except Exception:
                db.rollback()
                log.exception("Scan task %s crashed", task.id)
                fail_shop_task(db, task.id, error_message="Something went wrong while reading this shop.")
                db.commit()
    finally:
        if owns_session:
            db.close()
