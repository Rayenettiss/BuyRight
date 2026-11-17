"""Service layer for first-scrape jobs (M5-01).

A *first-scrape job* kicks off one ``ShopTask`` for every active shop the user
has selected during onboarding.  Each task runs independently — a failure in
one shop does not block the others and the overall job is marked ``partial``
rather than ``failed``.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models.catalog import Shop
from app.models.jobs import (
    JobStatus,
    ScrapeJob,
    ShopTask,
    ShopTaskStatus,
)
from app.models.profile import user_shops
from app.models.user import User
from app.schemas.jobs import ScrapeJobCreated, ScrapeJobRead, ShopTaskRead
from app.services.onboarding import require_scan_ready

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _shop_task_read(task: ShopTask) -> ShopTaskRead:
    return ShopTaskRead(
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
    return ScrapeJobRead(
        id=job.id,
        status=job.status,
        total_products=job.total_products,
        progress_pct=_progress_pct(job),
        started_at=job.started_at,
        finished_at=job.finished_at,
        shop_tasks=[_shop_task_read(t) for t in job.shop_tasks],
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


def list_jobs(db: Session, user: User) -> list[ScrapeJobRead]:
    """Return all jobs for a user, most recent first."""
    jobs = list(
        db.scalars(
            select(ScrapeJob)
            .where(ScrapeJob.user_id == user.id)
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


def simulate_job_progress(job_id: int) -> None:
    """Simulate sequential shop-by-shop scan execution for demonstration."""
    import time

    from app.core.db import SessionLocal

    db = SessionLocal()
    try:
        job = db.scalar(
            select(ScrapeJob)
            .where(ScrapeJob.id == job_id)
            .options(selectinload(ScrapeJob.shop_tasks))
        )
        if not job or not job.shop_tasks:
            return

        products_per_shop = [214, 96, 150, 80, 110]
        for idx, task in enumerate(job.shop_tasks):
            if task.status == ShopTaskStatus.COMPLETED:
                continue

            # 1. Start scanning this shop
            start_shop_task(db, task.id)
            db.commit()
            time.sleep(2.0)

            # 2. Complete scanning this shop
            count = products_per_shop[idx % len(products_per_shop)]
            complete_shop_task(db, task.id, products_found=count)
            db.commit()
            time.sleep(1.0)
    except Exception as e:
        log.error("Error in simulate_job_progress: %s", e)
    finally:
        db.close()

