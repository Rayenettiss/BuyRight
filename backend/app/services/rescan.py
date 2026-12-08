"""A new scan when the user changes what to scan (categories, shops, wanted products).

The first scan is started by the scan screen after setup; this only covers
later edits. A budget-only change needs no scan: prices do not depend on the
budget and verdicts are computed per request (rule 5).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from enum import StrEnum

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.jobs import JobKind, ScrapeJob
from app.models.profile import WantedProduct, user_categories, user_shops
from app.models.user import User
from app.services import jobs

logger = logging.getLogger("app.rescan")


class RescanStatus(StrEnum):
    STARTED = "started"  # a new scan job runs in the background
    NOT_NEEDED = "not_needed"  # nothing that drives the scan changed, or no first scan yet
    ALREADY_RUNNING = "already_running"  # a scan is running: it reads the new choices next time
    NOT_READY = "not_ready"  # setup no longer allows a scan (e.g. no shop left)


@dataclass(frozen=True)
class Rescan:
    status: RescanStatus
    job_id: int | None = None


@dataclass(frozen=True)
class ScanInputs:
    """What decides what a scan reads."""

    category_ids: frozenset[int]
    shop_ids: frozenset[int]
    wanted: frozenset[str]


def scan_inputs(db: Session, user: User) -> ScanInputs:
    return ScanInputs(
        category_ids=frozenset(
            db.scalars(
                select(user_categories.c.category_id).where(user_categories.c.user_id == user.id)
            )
        ),
        shop_ids=frozenset(
            db.scalars(select(user_shops.c.shop_id).where(user_shops.c.user_id == user.id))
        ),
        wanted=frozenset(
            " ".join(label.split()).casefold()
            for label in db.scalars(
                select(WantedProduct.label).where(WantedProduct.user_id == user.id)
            )
        ),
    )


def rescan_if_changed(
    db: Session, user: User, before: ScanInputs, background_tasks: BackgroundTasks
) -> Rescan:
    """Starts a scan when the saved choices differ from *before* (call after commit)."""
    if scan_inputs(db, user) == before:
        return Rescan(RescanStatus.NOT_NEEDED)
    has_scanned = db.scalar(select(ScrapeJob.id)
        .where(ScrapeJob.user_id == user.id, ScrapeJob.kind == JobKind.SCAN)
        .limit(1))
    if has_scanned is None:
        return Rescan(RescanStatus.NOT_NEEDED)  # the scan screen starts the first one
    try:
        created = jobs.create_first_scrape(db, user)
        db.commit()
    except AppError as exc:
        db.rollback()
        if exc.code == "JOB_ALREADY_RUNNING":
            return Rescan(RescanStatus.ALREADY_RUNNING)
        logger.info("No rescan for user %s: %s", user.id, exc.code)
        return Rescan(RescanStatus.NOT_READY)

    # Imported here: the scan runner pulls in the adapters and the embedder.
    from app.services.scan_runner import run_scan_job

    background_tasks.add_task(run_scan_job, created.id)
    return Rescan(RescanStatus.STARTED, created.id)
