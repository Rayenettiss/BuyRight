"""Service layer for first-scrape jobs (M5-01).

A *first-scrape job* kicks off one ``ShopTask`` for every active shop the user
has selected during onboarding.  Each task runs independently — a failure in
one shop does not block the others and the overall job is marked ``partial``
rather than ``failed``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.errors import AppError
from app.models.catalog import Shop
from app.models.jobs import (
    JobKind,
    JobStatus,
    ScrapeJob,
    ShopTask,
    ShopTaskStatus,
)
from app.models.profile import user_shops
from app.models.user import User
from app.schemas.jobs import ScrapeJobCreated, ScrapeJobRead, ShopTaskRead
from app.services.onboarding import require_scan_ready
from app.services.scan_events import hub, task_progress_pct

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _task_pct(task: ShopTask, live: dict | None) -> int:
    if live is not None and task.id in live["tasks"]:
        return live["tasks"][task.id]["progress_pct"]
    return task_progress_pct(str(task.status), 0, 0, 0.0, None)


#: error_message starts of a shop task that fell back to the products already saved.
FALLBACK_PREFIXES = ("Live scan unavailable", "Live scan disabled")


def is_saved_fallback(task: ShopTask) -> bool:
    """True when the shop could not be read live and its saved products are shown
    (the task ends COMPLETED with a "Live scan unavailable/disabled" note)."""
    return task.status is ShopTaskStatus.COMPLETED and bool(
        task.error_message and task.error_message.startswith(FALLBACK_PREFIXES)
    )


def _shop_task_read(task: ShopTask, live: dict | None = None) -> ShopTaskRead:
    return ShopTaskRead(
        source="saved" if is_saved_fallback(task) else "live",
        progress_pct=_task_pct(task, live),
        id=task.id,
        shop_id=task.shop_id,
        shop_name=task.shop.name,
        status=task.status,
        products_found=task.products_found,
        error_message=task.error_message,
        started_at=task.started_at,
        finished_at=task.finished_at,
    )


def _progress_pct(job: ScrapeJob) -> int:
    """Return 0-100 percentage based on completed + failed tasks."""
    tasks = job.shop_tasks
    if not tasks:
        return 0
    done = sum(
        1
        for t in tasks
        if t.status in (ShopTaskStatus.COMPLETED, ShopTaskStatus.FAILED)
    )
    return int(done / len(tasks) * 100)


def _job_read(job: ScrapeJob) -> ScrapeJobRead:
    live = hub.progress(job.id)
    return ScrapeJobRead(
        id=job.id,
        status=job.status,
        kind=job.kind,
        query=job.query,
        search_id=job.search_id,
        total_products=job.total_products,
        progress_pct=_progress_pct(job),
        started_at=job.started_at,
        finished_at=job.finished_at,
        shop_tasks=[_shop_task_read(t, live) for t in job.shop_tasks],
    )


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


def create_first_scrape(
    db: Session, user: User, shop_ids: list[int] | None = None
) -> ScrapeJobCreated:
    """Create a first-scrape job with one task per selected shop.

    Raises 409 SETUP_INCOMPLETE when the profile or shopping section is missing,
    and 409 JOB_ALREADY_RUNNING if the user already has a running/pending job.
    Without ``shop_ids`` the scan uses the shops the user picked (user_shops).
    """
    require_scan_ready(db, user)

    # Prevent duplicate running jobs
    existing = db.scalar(
        select(ScrapeJob).where(
            ScrapeJob.user_id == user.id,
            ScrapeJob.kind == JobKind.SCAN,  # a live search does not block a scan
            ScrapeJob.status.in_([JobStatus.PENDING, JobStatus.RUNNING]),
        )
    )
    if existing is not None:
        raise AppError(
            409,
            "JOB_ALREADY_RUNNING",
            "A scrape job is already in progress",
        )

    if shop_ids is not None:
        if not shop_ids:
            raise AppError(
                422,
                "NO_ACTIVE_SHOPS",
                "There are no active shops to scan",
                field="shop_ids",
            )
        unique_ids = list(dict.fromkeys(shop_ids))
        shops = list(
            db.scalars(
                select(Shop)
                .where(Shop.id.in_(unique_ids), Shop.is_active.is_(True))
                .order_by(Shop.id)
            ).all()
        )
        if len(shops) != len(unique_ids):
            raise AppError(
                422,
                "INVALID_SHOP_IDS",
                "One or more requested shops do not exist or are inactive",
                field="shop_ids",
            )
    else:
        # The shops the user picked during setup (only the ones still active).
        shops = list(
            db.scalars(
                select(Shop)
                .join(user_shops, user_shops.c.shop_id == Shop.id)
                .where(user_shops.c.user_id == user.id, Shop.is_active.is_(True))
                .order_by(Shop.id)
            ).all()
        )
        if not shops:
            # Fallback to all active shops if none in user_shops
            shops = list(
                db.scalars(
                    select(Shop).where(Shop.is_active.is_(True)).order_by(Shop.id)
                ).all()
            )
        if not shops:
            raise AppError(
                422,
                "NO_ACTIVE_SHOPS",
                "There are no active shops to scan",
            )

    now = datetime.now(UTC)
    job = ScrapeJob(
        user_id=user.id,
        status=JobStatus.RUNNING,
        started_at=now,
    )
    db.add(job)
    db.flush()

    for shop in shops:
        task = ShopTask(
            job_id=job.id,
            shop_id=shop.id,
            status=ShopTaskStatus.PENDING,
        )
        db.add(task)

    db.flush()
    db.commit()

    return ScrapeJobCreated(
        id=job.id,
        status=job.status,
        shop_count=len(shops),
    )


def running_search_job(db: Session, user: User) -> ScrapeJob | None:
    """The user's live search that still runs. One that started long ago (a crashed
    process) is ignored, so it can never block new searches."""
    since = datetime.now(UTC) - timedelta(minutes=settings.search_live_stale_minutes)
    return db.scalar(
        select(ScrapeJob)
        .where(
            ScrapeJob.user_id == user.id,
            ScrapeJob.kind == JobKind.SEARCH,
            ScrapeJob.status.in_([JobStatus.PENDING, JobStatus.RUNNING]),
            ScrapeJob.created_at >= since,
        )
        .options(selectinload(ScrapeJob.shop_tasks))
        .order_by(ScrapeJob.id.desc())
        .limit(1)
    )


def create_search_scan(
    db: Session, user: User, *, search_id: int, query: str, shop_ids: list[int]
) -> int:
    """A live search job: one task per shop, to read each shop for the words of
    *query*. Needs no setup (search works without it). Returns the job id; the
    caller schedules ``run_scan_job``."""
    job = ScrapeJob(
        user_id=user.id,
        kind=JobKind.SEARCH,
        query=query[:500],
        search_id=search_id,
        status=JobStatus.RUNNING,
        started_at=datetime.now(UTC),
    )
    db.add(job)
    db.flush()
    for shop_id in dict.fromkeys(shop_ids):
        db.add(ShopTask(job_id=job.id, shop_id=shop_id, status=ShopTaskStatus.PENDING))
    db.commit()
    return job.id


def get_job(db: Session, user: User, job_id: int) -> ScrapeJobRead:
    """Return the full job status including per-shop task progress."""
    job = db.scalar(
        select(ScrapeJob)
        .where(ScrapeJob.id == job_id, ScrapeJob.user_id == user.id)
        .options(selectinload(ScrapeJob.shop_tasks).selectinload(ShopTask.shop))
    )
    if job is None:
        raise AppError(404, "JOB_NOT_FOUND", "Scrape job not found")
    return _job_read(job)


def job_snapshot(db: Session, user: User, job_id: int) -> dict:
    """The WebSocket's first message: the job as GET /jobs/{id} gives it, plus the
    pages planned/done of each shop and the job's percentage (live when the job
    runs in this process, else worked out from the task statuses)."""
    job = get_job(db, user, job_id)
    live = hub.progress(job_id)
    data = job.model_dump(mode="json")
    if live is not None:
        data["progress_pct"] = live["progress_pct"]
    elif job.shop_tasks:
        data["progress_pct"] = int(
            sum(t.progress_pct for t in job.shop_tasks) / len(job.shop_tasks)
        )
    for task in data["shop_tasks"]:
        state = live["tasks"].get(task["id"]) if live else None
        task["pages_planned"] = state["pages_planned"] if state else 0
        task["pages_done"] = state["pages_done"] if state else 0
    return {"type": "snapshot", **data}


def list_jobs(db: Session, user: User) -> list[ScrapeJobRead]:
    """Return all scan jobs for a user, most recent first (live search jobs are
    followed through their own id, never listed)."""
    jobs = list(
        db.scalars(
            select(ScrapeJob)
            .where(ScrapeJob.user_id == user.id, ScrapeJob.kind == JobKind.SCAN)
            .options(selectinload(ScrapeJob.shop_tasks).selectinload(ShopTask.shop))
            .order_by(ScrapeJob.id.desc())
        )
        .unique()
        .all()
    )
    return [_job_read(j) for j in jobs]


# ---------------------------------------------------------------------------
# Task processing (called by the scan runner / background worker)
# ---------------------------------------------------------------------------


def start_shop_task(db: Session, task_id: int) -> ShopTask:
    """Mark a shop task as running."""
    task = db.get(ShopTask, task_id)
    if task is None:
        raise AppError(404, "TASK_NOT_FOUND", "Shop task not found")
    task.status = ShopTaskStatus.RUNNING
    task.started_at = datetime.now(UTC)
    db.flush()
    return task


def complete_shop_task(db: Session, task_id: int, *, products_found: int) -> ShopTask:
    """Mark a shop task as completed with the number of products found."""
    task = db.get(ShopTask, task_id)
    if task is None:
        raise AppError(404, "TASK_NOT_FOUND", "Shop task not found")
    task.status = ShopTaskStatus.COMPLETED
    task.products_found = products_found
    task.finished_at = datetime.now(UTC)
    db.flush()
    _maybe_finalize_job(db, task.job_id)
    return task


def fail_shop_task(db: Session, task_id: int, *, error_message: str) -> ShopTask:
    """Mark a shop task as failed with an error message."""
    task = db.get(ShopTask, task_id)
    if task is None:
        raise AppError(404, "TASK_NOT_FOUND", "Shop task not found")
    task.status = ShopTaskStatus.FAILED
    task.error_message = error_message
    task.finished_at = datetime.now(UTC)
    db.flush()
    _maybe_finalize_job(db, task.job_id)
    return task


def finalize_job(db: Session, job_id: int) -> None:
    """Settle the job's status once all its tasks are done (flush, no commit)."""
    _maybe_finalize_job(db, job_id)


def _maybe_finalize_job(db: Session, job_id: int) -> None:
    """Check if all tasks are done and finalize the job accordingly.

    - All completed → ``COMPLETED``
    - All failed → ``FAILED``
    - Mix of completed + failed → ``PARTIAL``
    """
    job = db.scalar(
        select(ScrapeJob)
        .where(ScrapeJob.id == job_id)
        .options(selectinload(ScrapeJob.shop_tasks))
    )
    if job is None:
        return

    tasks = job.shop_tasks
    if any(t.status in (ShopTaskStatus.PENDING, ShopTaskStatus.RUNNING) for t in tasks):
        return  # not all done yet

    completed = [t for t in tasks if t.status == ShopTaskStatus.COMPLETED]
    failed = [t for t in tasks if t.status == ShopTaskStatus.FAILED]

    job.total_products = sum(t.products_found for t in completed)
    job.finished_at = datetime.now(UTC)

    if failed and not completed:
        job.status = JobStatus.FAILED
    elif failed and completed:
        job.status = JobStatus.PARTIAL
    else:
        job.status = JobStatus.COMPLETED

    db.flush()


def _persist_scraped_items(
    db: Session,
    shop: Shop,
    products_data: list,
    offers_data: list,
) -> int:
    if not products_data:
        return 0

    from app.models.catalog import Product, ProductOffer
    from app.models.profile import Category

    categories = {c.name.casefold(): c for c in db.scalars(select(Category)).all()}
    default_cat = db.scalar(select(Category).order_by(Category.id))
    if not default_cat:
        default_cat = Category(name="General")
        db.add(default_cat)
        db.flush()

    products: dict[str, Product] = {}
    for item in products_data:
        cat_key = (item.category or "").casefold()
        category = categories.get(cat_key, default_cat)

        prod = db.scalar(select(Product).where(Product.catalog_key == item.source_key))
        if prod is None:
            prod = Product(
                catalog_key=item.source_key,
                name=item.name[:200],
                brand=item.brand[:100] if item.brand else None,
                description=item.description,
                category_id=category.id,
                specifications=item.specifications,
                image_url=item.image_url[:1000] if item.image_url else None,
            )
            db.add(prod)
            db.flush()
        else:
            prod.name = item.name[:200]
            if item.brand:
                prod.brand = item.brand[:100]
            if item.description:
                prod.description = item.description
            if item.image_url:
                prod.image_url = item.image_url[:1000]
            prod.category_id = category.id
        products[item.source_key] = prod

    checked_at = datetime.now(UTC)
    for item in offers_data:
        prod = products.get(item.product_key)
        if not prod:
            continue
        offer = db.scalar(
            select(ProductOffer).where(
                ProductOffer.shop_id == shop.id,
                ProductOffer.external_id == item.external_id,
            )
        )
        if offer is None:
            offer = ProductOffer(
                shop_id=shop.id,
                external_id=item.external_id[:160],
                product_id=prod.id,
                price=item.price,
                currency=item.currency or "TND",
                product_url=item.product_url[:1000],
                availability=item.availability or "unknown",
                last_checked_at=checked_at,
            )
            db.add(offer)
        else:
            offer.price = item.price
            offer.currency = item.currency or "TND"
            offer.product_url = item.product_url[:1000]
            offer.availability = item.availability or "unknown"
            offer.last_checked_at = checked_at

    db.flush()
    return len(products_data)


def run_scrape_job(job_id: int, max_pages: int = 15) -> None:
    """Run real scraping for each shop in job.shop_tasks using active adapters."""
    from app.core.db import SessionLocal
    from app.models.catalog import ProductOffer
    from app.models.jobs import ScrapeJob, ShopTask, ShopTaskStatus
    from scripts.adapters.electro_tounes import ElectroTounesAdapter
    from scripts.adapters.spacenet import SpaceNetAdapter
    from scripts.adapters.tunisianet import TunisianetAdapter

    # Active scope only (M6-08): Tunisianet, SpaceNet, Electro Tounes.
    adapter_map = {
        "tunisianet": TunisianetAdapter,
        "spacenet": SpaceNetAdapter,
        "electro-tounes": ElectroTounesAdapter,
    }

    if max_pages < 1:
        max_pages = 1

    db = SessionLocal()
    try:
        job = db.scalar(
            select(ScrapeJob)
            .where(ScrapeJob.id == job_id)
            .options(selectinload(ScrapeJob.shop_tasks).selectinload(ShopTask.shop))
        )
        if not job or not job.shop_tasks:
            return

        for task in job.shop_tasks:
            if task.status in (ShopTaskStatus.COMPLETED, ShopTaskStatus.FAILED):
                continue

            shop = task.shop
            start_shop_task(db, task.id)
            db.commit()

            adapter_cls = adapter_map.get(shop.slug) if shop else None
            if not adapter_cls:
                count = (
                    db.scalar(
                        select(func.count(ProductOffer.id)).where(ProductOffer.shop_id == shop.id)
                    )
                    if shop
                    else 0
                )
                complete_shop_task(db, task.id, products_found=count or 0)
                db.commit()
                continue

            kwargs = {"max_pages": max_pages}
            if shop.slug == "spacenet":
                kwargs["delay_seconds"] = 1.0

            try:
                adapter = adapter_cls(**kwargs)
                try:
                    products_data = adapter.products()
                    offers_data = adapter.offers()
                finally:
                    adapter.close()

                count = _persist_scraped_items(db, shop, products_data, offers_data)
                complete_shop_task(db, task.id, products_found=count)
                db.commit()
            except Exception as exc:
                log.warning("Scraper failed for shop %s: %s", getattr(shop, "slug", "unknown"), exc)
                fail_shop_task(db, task.id, error_message=str(exc)[:160])
                db.commit()
    except Exception as e:
        log.error("Error running scrape job %s: %s", job_id, e)
    finally:
        db.close()


simulate_job_progress = run_scrape_job
