"""Checks one offer's shop page now: before "Go to shop" and when a price is
older than 24 hours (M7-04, rule 28).

A removed page (404, 410, or a redirect away from the product) marks the
offer unavailable, so it is never recommended again. A page that answers
refreshes the price, the availability and ``last_checked_at``. When the page
cannot be checked politely (robots.txt, the shop's pace, a block, a network
error) the offer is left as it is and the result says "unchecked".

Politeness: robots.txt is read at most once an hour per shop and reused, and
a shop is asked at most once per its crawl delay; a check that would have to
wait longer is skipped instead (the user is waiting on it).
"""

from __future__ import annotations

import importlib
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy.orm import Session

from app.models.catalog import ProductOffer, Shop
from app.models.enums import ShopReader
from app.services.scan_runner import ADAPTERS

logger = logging.getLogger("app.offer_check")

UNAVAILABLE = "unavailable"

#: Offers saved by the demo catalog (scripts/adapters/demo.py) point to pages
#: that do not exist on the real shops.
DEMO_PREFIX = "demo:"

#: A price older than this is checked again before "Fits your budget" (M7-04).
STALE_AFTER = timedelta(hours=24)

CHECK_TIMEOUT = 8.0
ROBOTS_TTL = 3600.0


class CheckStatus(StrEnum):
    OK = "ok"
    GONE = "gone"
    UNCHECKED = "unchecked"


@dataclass(frozen=True)
class OfferCheck:
    status: CheckStatus
    offer: ProductOffer
    detail: str = ""


#: Builds the adapter that reads one page of a shop (None: the shop has none).
CheckerFactory = Callable[[Shop], Any]


def default_checker_factory(shop: Shop) -> Any:
    if shop.reader == ShopReader.WEB_CATALOG:
        # A shop a user added: the generic reader, every request behind the SSRF guard.
        from app.core.safe_http import GuardedTransport
        from scripts.adapters.web_catalog import WebCatalogAdapter

        return WebCatalogAdapter(
            shop_slug=shop.slug,
            base_url=shop.base_url,
            transport=GuardedTransport(),
            max_pages=1,
            timeout=CHECK_TIMEOUT,
            delay_seconds=0,
        )
    if shop.slug not in ADAPTERS:
        return None
    module_name, class_name = ADAPTERS[shop.slug]
    adapter_class = getattr(importlib.import_module(module_name), class_name)
    return adapter_class(max_pages=1, timeout=CHECK_TIMEOUT, delay_seconds=0)


# ── Politeness state, per process ────────────────────────────────────

_lock = threading.Lock()
_robots: dict[str, tuple[Any, float, float]] = {}  # slug -> (parser, crawl delay, read at)
_last_request: dict[str, float] = {}  # slug -> monotonic time of the last check


def reset_politeness() -> None:
    """Forget cached robots.txt and request times (tests)."""
    with _lock:
        _robots.clear()
        _last_request.clear()


def _cached_robots(slug: str) -> tuple[Any, float] | None:
    with _lock:
        cached = _robots.get(slug)
    if cached is None or time.monotonic() - cached[2] > ROBOTS_TTL:
        return None
    return cached[0], cached[1]


def _too_soon(slug: str, crawl_delay: float) -> bool:
    with _lock:
        last = _last_request.get(slug)
    return last is not None and crawl_delay > 0 and time.monotonic() - last < crawl_delay


# ── Checks ───────────────────────────────────────────────────────────


def is_stale(offer: ProductOffer, now: datetime | None = None) -> bool:
    """True when the offer's price was never read, or read more than 24 h ago."""
    if offer.last_checked_at is None:
        return True
    now = now or datetime.now(UTC)
    checked = offer.last_checked_at
    if checked.tzinfo is None:
        checked = checked.replace(tzinfo=UTC)
    return now - checked > STALE_AFTER


def _mark_gone(db: Session, offer: ProductOffer, now: datetime, detail: str) -> OfferCheck:
    offer.availability = UNAVAILABLE
    offer.last_checked_at = now
    db.flush()
    logger.info("Offer %s is gone from %s: %s", offer.id, offer.product_url, detail)
    return OfferCheck(CheckStatus.GONE, offer, detail)


def check_offer(
    db: Session,
    offer: ProductOffer,
    *,
    factory: CheckerFactory = default_checker_factory,
    now: datetime | None = None,
) -> OfferCheck:
    """Checks the offer's page and updates the offer (flush, no commit). Never raises."""
    now = now or datetime.now(UTC)
    url = offer.product_url or ""
    if offer.external_id.startswith(DEMO_PREFIX):
        return _mark_gone(db, offer, now, "demo offer: the page does not exist")
    if not url.startswith(("http://", "https://")):
        return _mark_gone(db, offer, now, "no valid link to the shop")

    shop = offer.shop
    try:
        adapter = factory(shop)
    except Exception:
        logger.exception("Could not build the page checker for %s", shop.slug)
        return OfferCheck(CheckStatus.UNCHECKED, offer, "no checker")
    if adapter is None:
        return OfferCheck(CheckStatus.UNCHECKED, offer, "no live adapter for this shop")

    try:
        with adapter:
            cached = _cached_robots(shop.slug)
            if cached is not None:
                adapter.use_robots(*cached)
                if _too_soon(shop.slug, cached[1]):
                    return OfferCheck(CheckStatus.UNCHECKED, offer, "the shop asks to wait")
            result = adapter.check_page(url)
            robots, crawl_delay = adapter.robots_state()
            with _lock:
                _last_request[shop.slug] = time.monotonic()
                if robots is not None and cached is None:
                    _robots[shop.slug] = (robots, crawl_delay, time.monotonic())
    except Exception as exc:  # a check never breaks the page that asked for it
        logger.warning("Checking offer %s failed: %s", offer.id, exc)
        return OfferCheck(CheckStatus.UNCHECKED, offer, str(exc))

    if result.status == "gone":
        return _mark_gone(db, offer, now, result.detail)
    if result.status != "ok":
        return OfferCheck(CheckStatus.UNCHECKED, offer, result.detail)

    if result.offer is not None and result.offer.price > 0:
        offer.price = result.offer.price
        offer.currency = result.offer.currency
        offer.availability = result.offer.availability
        offer.last_checked_at = now
    if result.product is not None and result.product.image_url and not offer.product.image_url:
        offer.product.image_url = result.product.image_url
    db.flush()
    return OfferCheck(CheckStatus.OK, offer)
