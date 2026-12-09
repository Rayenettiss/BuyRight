"""Add a shop from a link the user pasted (M6-03).

The link is validated first (http/https, no credentials, standard ports, no IP
address, no private or local host). A domain BuyRight already knows is only added
to the user's shops, with no network call. An unknown domain gets a bounded trial
read through the SSRF guard (app.core.safe_http): a few product pages, at most
TRIAL_SECONDS. Nothing is saved unless the trial finds at least MIN_PRODUCTS
products with a name and a price.
"""

from __future__ import annotations

import ipaddress
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core import safe_http
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.errors import AppError
from app.core.safe_http import (
    GuardedTransport,
    HostNotFoundError,
    ReadDeadlineError,
    ResponseTooLargeError,
    UnsafeAddressError,
    UnsafeUrlError,
    check_host_name,
    is_public_ip,
)
from app.models.catalog import Shop
from app.models.enums import ShopReader
from app.models.profile import user_shops
from app.models.user import User
from app.services import scan_runner
from app.services.indexer import index_products
from app.services.onboarding import sync_setup_flag
from scripts.adapters.base import CatalogOffer, CatalogProduct
from scripts.adapters.web_catalog import (
    AccessRefused,
    CollectionError,
    CrawlDelayTooLong,
    RedirectRefused,
    RobotsUnavailable,
    WebCatalogAdapter,
)

log = logging.getLogger("app.shop_link")

TRIAL_SECONDS = 20.0
TRIAL_PAGES = 5
MIN_PRODUCTS = 3
TRIAL_REQUEST_TIMEOUT = 6.0
TRIAL_MAX_SITEMAPS = 4
TRIAL_MAX_CRAWL_DELAY = 3.0
DAILY_NEW_SHOPS = 10
MAX_URL_LENGTH = 2048

_TRIALS = threading.BoundedSemaphore(2)

_INVALID = "this is not a valid web link."
_PRIVATE = "the link points to a private or local address."
_PATH_STOPWORDS = {
    "html", "php", "index", "product", "products", "produit", "produits",
    "category", "categorie", "collections",
}  # fmt: skip
_GENERIC_FIRST_LABELS = {"shop", "store", "boutique", "m"}


class ShopLinkRefused(Exception):
    """The link cannot be added. ``reason`` is a sentence shown to the user."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ShopLink:
    url: str
    scheme: str
    host: str
    domain: str
    path: str

    @property
    def base_url(self) -> str:
        return f"{self.scheme}://{self.host}"


def parse_shop_link(raw: str) -> ShopLink:
    """Validate a pasted link. Raises ShopLinkRefused with the reason."""
    text = (raw or "").strip()
    if not text or len(text) > MAX_URL_LENGTH:
        raise ShopLinkRefused(_INVALID)
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        raise ShopLinkRefused(_INVALID) from None
    if parts.scheme.lower() not in ("http", "https"):
        raise ShopLinkRefused("only http and https links are accepted.")
    if parts.username or parts.password or "@" in parts.netloc:
        raise ShopLinkRefused("links with a user name or password are not accepted.")
    if port not in (None, 80, 443):
        raise ShopLinkRefused("only the standard web ports (80 and 443) are accepted.")
    hostname = parts.hostname
    if not hostname:
        raise ShopLinkRefused(_INVALID)
    host = hostname.rstrip(".").lower()
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is None:
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            raise ShopLinkRefused(_INVALID) from None
        if not host or len(host) > 253 or any(not label for label in host.split(".")):
            raise ShopLinkRefused(_INVALID)
    else:
        if not is_public_ip(ip):
            raise ShopLinkRefused(_PRIVATE)
        raise ShopLinkRefused("use the shop's web address, not an IP address.")
    try:
        check_host_name(host)
    except UnsafeAddressError:
        raise ShopLinkRefused(_PRIVATE) from None
    scheme = parts.scheme.lower()
    path = parts.path or "/"
    url = f"{scheme}://{host}{path}"
    if len(url) > 1000:
        raise ShopLinkRefused(_INVALID)
    return ShopLink(
        url=url, scheme=scheme, host=host, domain=host.removeprefix("www."), path=path
    )


def _clean(domain: str) -> str:
    return domain.lower().removeprefix("www.")


def match_shop(db: Session, domain: str) -> Shop | None:
    """The shop BuyRight already has for this domain (exact first, then a subdomain)."""
    wanted = _clean(domain)
    subdomain_match = None
    for shop in db.scalars(select(Shop)):
        known = _clean(shop.domain)
        if wanted == known:
            return shop
        if wanted.endswith("." + known) and subdomain_match is None:
            subdomain_match = shop
    return subdomain_match


@dataclass
class ShopLinkChecker:
    """The network side of a trial, replaceable in tests (no DNS, no real HTTP)."""

    resolver: Callable[[str], list[str]] | None = None
    inner_transport_factory: Callable[[], httpx.BaseTransport] | None = None
    clock: Callable[[], float] = time.monotonic

    def resolve(self, host: str) -> list[str]:
        return (self.resolver or safe_http.resolve_host)(host)

    def transport(self, deadline: float) -> GuardedTransport:
        inner = self.inner_transport_factory() if self.inner_transport_factory else None
        return GuardedTransport(
            inner=inner, resolver=self.resolve, deadline=deadline, clock=self.clock
        )


@dataclass(frozen=True)
class ShopLinkOutcome:
    status: str
    shop: Shop
    products_found: int
    product_ids: list[int]


def _path_words(path: str) -> tuple[str, ...]:
    words: list[str] = []
    for word in re.findall(r"[a-z]{3,}", path.lower()):
        if word not in _PATH_STOPWORDS and word not in words:
            words.append(word)
    return tuple(words[:5])


def trial_read(
    link: ShopLink, slug: str, checker: ShopLinkChecker
) -> tuple[list[CatalogProduct], list[CatalogOffer]]:
    """Read a few product pages of an unknown shop. Raises ShopLinkRefused."""
    try:
        addresses = checker.resolve(link.host)
    except HostNotFoundError:
        raise ShopLinkRefused("we could not find this website.") from None
    if not addresses or not all(is_public_ip(a) for a in addresses):
        raise ShopLinkRefused(_PRIVATE)

    deadline = checker.clock() + TRIAL_SECONDS
    plan = {"pages": 0}
    skipped: list[str] = []
    found: dict[str, tuple[CatalogProduct, CatalogOffer]] = {}
    seen_product_pages = {"n": 0}

    def collect(kind: str, detail: object) -> None:
        if kind == "plan":
            plan["pages"] = int(detail)  # type: ignore[arg-type]
        elif kind == "skipped":
            skipped.append(str(detail[1]))  # type: ignore[index]
        elif kind == "product":
            product, offer = detail  # type: ignore[misc]
            seen_product_pages["n"] += 1
            if offer is not None and offer.price > 0 and (product.name or "").strip():
                found[product.source_key] = (product, offer)

    adapter = WebCatalogAdapter(
        shop_slug=slug,
        base_url=link.base_url,
        transport=checker.transport(deadline),
        timeout=TRIAL_REQUEST_TIMEOUT,
        max_pages=TRIAL_PAGES,
        delay_seconds=0.5,
        time_budget=TRIAL_SECONDS - 5,
        prefer_keywords=_path_words(link.path),
        max_sitemaps=TRIAL_MAX_SITEMAPS,
        max_retry_after=2.0,
        max_crawl_delay=TRIAL_MAX_CRAWL_DELAY,
        on_progress=collect,
    )
    with adapter:
        try:
            adapter.products()
        except UnsafeAddressError:
            raise ShopLinkRefused(_PRIVATE) from None
        except (UnsafeUrlError, RedirectRefused):
            raise ShopLinkRefused("the site sends us to another website or port.") from None
        except HostNotFoundError:
            raise ShopLinkRefused("we could not find this website.") from None
        except ReadDeadlineError:
            if len(found) < MIN_PRODUCTS:
                raise ShopLinkRefused("the site didn't answer in time.") from None
        except ResponseTooLargeError:
            raise ShopLinkRefused("the site sent a page that is too large.") from None
        except CrawlDelayTooLong:
            raise ShopLinkRefused(
                "the site asks robots to wait too long between pages for a quick check."
            ) from None
        except RobotsUnavailable as exc:
            if isinstance(exc.__cause__, RedirectRefused):
                raise ShopLinkRefused("the site sends us to another website or port.") from None
            if exc.refused:
                raise ShopLinkRefused("the site refused our reader.") from None
            raise ShopLinkRefused(
                "we could not read its robots.txt, so we don't read it."
            ) from None
        except AccessRefused:
            raise ShopLinkRefused("the site refused our reader.") from None
        except CollectionError:
            raise ShopLinkRefused("the site didn't answer.") from None

        try:
            allowed = adapter.can_read(link.base_url + "/")
        except Exception:  # robots.txt is cached by now; be safe if it is not
            allowed = False
    if not allowed or (
        not found and skipped and all(r == "disallowed by robots.txt" for r in skipped)
    ):
        raise ShopLinkRefused("its robots.txt does not allow us to read it.")
    if plan["pages"] == 0 or seen_product_pages["n"] == 0:
        raise ShopLinkRefused("we found no product pages on it.")
    if len(found) < MIN_PRODUCTS:
        n = len(found)
        raise ShopLinkRefused(
            f"we found only {n} product{'s' if n != 1 else ''} with a name and a price "
            f"(we need {MIN_PRODUCTS})."
        )
    products = [p for p, _ in found.values()]
    offers = [o for _, o in found.values()]
    return products, offers


def _shop_name(domain: str) -> str:
    labels = domain.split(".")
    name = labels[0]
    if name in _GENERIC_FIRST_LABELS and len(labels) > 2:
        name = labels[1]
    return name.replace("-", " ").replace("_", " ").title()[:100]


def _unique_slug(db: Session, domain: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", domain.lower()).strip("-")[:50] or "shop"
    taken = set(db.scalars(select(Shop.slug).where(Shop.slug.like(f"{base}%"))))
    slug, n = base, 1
    while slug in taken or slug in scan_runner.ADAPTERS:
        n += 1
        slug = f"{base}-{n}"
    return slug


def _add_to_user(db: Session, user: User, shop: Shop) -> None:
    db.execute(
        pg_insert(user_shops)
        .values(user_id=user.id, shop_id=shop.id)
        .on_conflict_do_nothing()
    )
    sync_setup_flag(db, user)
    db.commit()


def _existing(db: Session, user: User, shop: Shop) -> ShopLinkOutcome:
    if not shop.is_active:
        raise ShopLinkRefused("it was removed from BuyRight.")
    _add_to_user(db, user, shop)
    return ShopLinkOutcome(
        "existing", shop, scan_runner.saved_offer_count(db, shop.id), []
    )


def add_shop_link(
    db: Session, user: User, raw: str, checker: ShopLinkChecker
) -> ShopLinkOutcome:
    """Add the shop of a link to the user's shops (raises AppError)."""
    try:
        return _add_shop_link(db, user, raw, checker)
    except ShopLinkRefused as exc:
        log.info("shop link refused: %s", exc.reason)
        raise AppError(
            422,
            "SHOP_NOT_SUPPORTED",
            f"This shop is not supported: {exc.reason}",
            field="url",
        ) from None


def _add_shop_link(
    db: Session, user: User, raw: str, checker: ShopLinkChecker
) -> ShopLinkOutcome:
    link = parse_shop_link(raw)
    shop = match_shop(db, link.domain)
    if shop is not None:
        return _existing(db, user, shop)

    if settings.scan_mode != "live":
        raise ShopLinkRefused("reading new shops is switched off.")

    since = datetime.now(UTC) - timedelta(hours=24)
    added_today = (
        db.scalar(
            select(func.count())
            .select_from(Shop)
            .where(Shop.added_by_user_id == user.id, Shop.created_at >= since)
        )
        or 0
    )
    if added_today >= DAILY_NEW_SHOPS:
        raise AppError(
            429, "RATE_LIMITED", f"You added {DAILY_NEW_SHOPS} shops today. Try again tomorrow."
        )

    if not _TRIALS.acquire(timeout=1):
        raise AppError(
            429, "RATE_LIMITED", "Another shop is being checked. Try again in a moment."
        )
    try:
        slug = _unique_slug(db, link.domain)
        products, offers = trial_read(link, slug, checker)
    finally:
        _TRIALS.release()

    try:
        with db.begin_nested():
            shop = Shop(
                name=_shop_name(link.domain),
                slug=slug,
                base_url=link.base_url,
                domain=link.domain,
                reader=ShopReader.WEB_CATALOG,
                added_by_user_id=user.id,
                is_active=True,
            )
            db.add(shop)
            db.flush()
            saved, ids = scan_runner.save_collected_ids(db, shop, products, offers)
            if saved < MIN_PRODUCTS:
                raise ShopLinkRefused(
                    f"we found only {saved} product{'s' if saved != 1 else ''} "
                    f"with a name and a price (we need {MIN_PRODUCTS})."
                )
    except IntegrityError:
        # The same domain or slug was added at the same moment (the savepoint is
        # already rolled back; the rest of the session is untouched).
        other = match_shop(db, link.domain)
        if other is None:
            raise ShopLinkRefused("we could not save it. Try again.") from None
        return _existing(db, user, other)

    _add_to_user(db, user, shop)
    return ShopLinkOutcome("added", shop, saved, ids)


def index_new_products(product_ids: list[int]) -> None:
    """Background task: index the products of a new shop. Never raises."""
    db = SessionLocal()
    try:
        embedder, qdrant = get_embedder(), get_optional_qdrant()
        if embedder is None or qdrant is None:
            return
        index_products(db, qdrant, embedder, product_ids)
        db.commit()
    except Exception as exc:
        db.rollback()
        log.warning("indexing the products of a new shop failed: %s", exc)
    finally:
        db.close()
