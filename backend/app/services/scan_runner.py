"""Runs the tasks of a scan job, one selected shop after the other.

For each shop: try a live read with the shop adapter and save what it returns; if
that fails (network, robots.txt, a blocked page, nothing found), use the products
already saved for that shop and say so on the task; if there are none, the task
fails. The job ends completed, partial or failed (see jobs._maybe_finalize_job).
"""

import importlib
import logging
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime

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

AdapterFactory = Callable[[str], AbstractContextManager]


def default_adapter_factory(slug: str) -> AbstractContextManager:
    """The live adapter of a shop (raises LookupError when the shop has none)."""
    if slug not in ADAPTERS:
        raise LookupError(f"No live adapter for {slug}")
    module_name, class_name = ADAPTERS[slug]
    adapter_class = getattr(importlib.import_module(module_name), class_name)
    return adapter_class(max_pages=settings.scan_max_pages)


def save_collected(db: Session, shop: Shop, products: list, offers: list) -> int:
    """Upsert what a live read returned; flush, no commit. Returns the offers saved.

    A product whose category is not in the catalog is skipped with its offers.
    Offers the read did not reach are left alone (a scan reads only a few pages).
    """
    categories = {c.name.casefold(): c.id for c in db.scalars(select(Category))}
    saved_products: dict[str, Product] = {}
    for item in products:
        category_id = categories.get(item.category.casefold())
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
            with adapter_factory(shop.slug) as adapter:
                products, offers = adapter.products(), adapter.offers()
            saved = save_collected(db, shop, products, offers)
            if saved > 0:
                complete_shop_task(db, task.id, products_found=saved)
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
