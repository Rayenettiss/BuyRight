"""Collector improvements: more results from the same polite crawl.

Every test uses a fake site (httpx.MockTransport); nothing reaches a real shop.
"""

import gzip
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

import scripts.adapters.web_catalog as web_catalog
from app.services.scan_runner import interest_keywords
from scripts.adapters.tunisianet import TunisianetAdapter
from scripts.adapters.web_catalog import CollectionError, _category

BASE = "https://www.tunisianet.com.tn"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(web_catalog.time, "sleep", lambda _s: None)


def _page(name: str, sku: str) -> str:
    return f"""<html><head><script type="application/ld+json">{{
      "@type":"Product","name":"{name}","sku":"{sku}",
      "offers":{{"price":"999","priceCurrency":"TND","availability":"https://schema.org/InStock"}}
    }}</script></head><body></body></html>"""


def _site(urls: list[tuple[str, str]], *, robots_sitemap: bool = True, extra=None):
    """Fake shop: a sitemap of (path, lastmod) product pages, each a product."""
    calls: list[str] = []
    sitemap = "".join(f"<url><loc>{BASE}{p}</loc><lastmod>{m}</lastmod></url>" for p, m in urls)

    def handler(request):
        calls.append(request.url.path)
        path = request.url.path
        if extra and (response := extra(request)) is not None:
            return response
        if path == "/robots.txt":
            line = f"Sitemap: {BASE}/products.xml\n" if robots_sitemap else ""
            return httpx.Response(200, text=f"User-agent: *\nDisallow: /private\n{line}")
        if path in ("/products.xml", "/sitemap.xml"):
            return httpx.Response(200, content=f"<urlset>{sitemap}</urlset>")
        if path.endswith(".html"):
            slug = path.rsplit("/", 1)[-1]
            return httpx.Response(200, text=_page(slug, slug))
        return httpx.Response(404)

    return handler, calls


def _collect(handler, **options):
    adapter = TunisianetAdapter(transport=httpx.MockTransport(handler), delay_seconds=0, **options)
    try:
        return adapter.products(), adapter.offers()
    finally:
        adapter.close()


def test_preferred_keywords_are_read_first_then_the_newest():
    handler, calls = _site([
        ("/tv/1-televiseur-samsung.html", "2026-01-01"),
        ("/old/2-pc-portable-hp.html", "2025-01-01"),
        ("/new/3-pc-portable-dell.html", "2026-06-01"),
        ("/x/4-souris.html", "2026-12-01"),
    ])

    _, offers = _collect(handler, max_pages=2, prefer_keywords=("pc portable",))

    product_calls = [c for c in calls if c.endswith(".html")]
    assert product_calls == ["/new/3-pc-portable-dell.html", "/old/2-pc-portable-hp.html"]
    assert len(offers) == 2


def test_recently_read_pages_are_skipped():
    handler, calls = _site([("/a/1-a.html", ""), ("/b/2-b.html", "")])

    _collect(handler, skip_urls=frozenset({f"{BASE}/a/1-a.html"}))

    assert "/a/1-a.html" not in calls and "/b/2-b.html" in calls


def test_time_budget_stops_reading_and_keeps_what_was_read(monkeypatch):
    clock = iter(range(10_000))  # each monotonic() call advances 1 s (sitemaps included)
    monkeypatch.setattr(web_catalog.time, "monotonic", lambda: next(clock))
    handler, calls = _site([(f"/p/{n}-p.html", "") for n in range(1, 20)])

    _, offers = _collect(handler, time_budget=12)

    assert 0 < len(offers) < 19


def test_sitemap_xml_is_tried_when_robots_declares_none():
    handler, calls = _site([("/p/1-laptop.html", "")], robots_sitemap=False)

    products, _ = _collect(handler)

    assert "/sitemap.xml" in calls and len(products) == 1


def test_gzipped_sitemap_is_read():
    body = gzip.compress(f"<urlset><url><loc>{BASE}/p/1-laptop.html</loc></url></urlset>".encode())

    def extra(request):
        if request.url.path == "/products.xml":
            return httpx.Response(200, content=body, headers={"Content-Type": "application/x-gzip"})
        return None

    handler, _ = _site([], extra=extra)
    products, _ = _collect(handler)

    assert len(products) == 1


def test_same_site_redirect_is_followed_after_a_robots_check():
    def extra(request):
        if request.url.path == "/old/1-laptop.html":
            return httpx.Response(301, headers={"Location": f"{BASE}/new/1-laptop.html"})
        return None

    handler, calls = _site([("/old/1-laptop.html", "")], extra=extra)
    _, offers = _collect(handler)

    assert calls[-1] == "/new/1-laptop.html" and len(offers) == 1
    assert offers[0].product_url == f"{BASE}/new/1-laptop.html"


@pytest.mark.parametrize(
    "location",
    ["https://other-site.test/1-laptop.html", f"{BASE}/private/1-laptop.html"],
)
def test_redirect_off_site_or_to_a_disallowed_path_is_not_followed(location):
    def extra(request):
        if request.url.path == "/old/1-laptop.html":
            return httpx.Response(302, headers={"Location": location})
        if request.url.path.startswith("/private"):
            pytest.fail("a disallowed redirect target was fetched")
        return None

    handler, _ = _site([("/old/1-laptop.html", "")], extra=extra)
    products, _ = _collect(handler)

    assert products == []  # the page is skipped, the run goes on


def test_429_with_retry_after_waits_then_continues(monkeypatch):
    waits = []
    monkeypatch.setattr(web_catalog.time, "sleep", waits.append)
    answered = {"n": 0}

    def extra(request):
        if request.url.path == "/p/1-laptop.html" and answered["n"] == 0:
            answered["n"] += 1
            return httpx.Response(429, headers={"Retry-After": "7"})
        return None

    handler, _ = _site([("/p/1-laptop.html", "")], extra=extra)
    adapter = TunisianetAdapter(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        assert len(adapter.offers()) == 1
        assert 7.0 in waits
        assert adapter.delay_seconds >= 2.0  # slowed down for the rest of the run
    finally:
        adapter.close()


def test_retry_after_longer_than_a_minute_stops_the_shop():
    def extra(request):
        if request.url.path == "/products.xml":
            return httpx.Response(429, headers={"Retry-After": "3600"})
        return None

    handler, _ = _site([], extra=extra)
    with pytest.raises(CollectionError, match="HTTP 429"):
        _collect(handler)


def test_403_still_stops_the_shop():
    def extra(request):
        if request.url.path == "/products.xml":
            return httpx.Response(403)
        return None

    handler, calls = _site([("/p/1-laptop.html", "")], extra=extra)
    with pytest.raises(CollectionError, match="HTTP 403"):
        _collect(handler)
    assert "/p/1-laptop.html" not in calls


def test_requests_announce_the_bot_and_accept_french():
    seen = {}

    def extra(request):
        seen.update(request.headers)
        return None

    handler, _ = _site([], extra=extra)
    _collect(handler)

    assert seen["user-agent"].startswith("BuyRightCatalogBot/")
    assert "fr" in seen["accept-language"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Casque Bluetooth JBL Tune 520BT", "Audio"),
        ("Enceinte portable JBL Go 3", "Audio"),
        ("Webcam headset casque", "Peripherals"),
        ("Lave-vaisselle Beko 13 couverts", "Dishwashers"),
        ("Lave linge frontal Samsung", "Washing Machines"),
        ("Machine à café Delonghi", "Coffee Machines"),
        ("Aspirateur sans sac Rowenta", "Vacuum Cleaners"),
        ("Micro-ondes Samsung 23L", "Kitchen Appliances"),
        ("Barre de son LG", "Home Cinema"),
        ("Manette DualSense PS5", "Gaming Accessories"),
        ("Redmi 13C 128 Go", "Smartphones"),
    ],
)
def test_new_categories(text, expected):
    assert _category(None, text) == expected


def test_interest_keywords_use_the_shops_words():
    words = interest_keywords(["Laptops", "Audio"], ["Laptop for programming"])

    assert "pc portable" in words and "casque" in words and "programming" in words
    assert "for" not in words


def test_interest_keywords_cover_processors_and_graphics_cards():
    words = interest_keywords(["Processors", "Graphics Cards"], [])

    assert "processeur" in words and "carte graphique" in words


def test_scan_skips_fresh_pages_and_still_counts_them(db, monkeypatch):
    from sqlalchemy import select

    from app.core.config import settings
    from app.models.catalog import Product, ProductOffer, Shop
    from app.models.jobs import JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
    from app.models.profile import Category
    from app.models.user import User
    from app.services.scan_runner import ScanOptions, run_scan_job

    monkeypatch.setattr(settings, "scan_mode", "live")
    category = db.scalar(select(Category).where(Category.name == "Laptops")) or Category(name="Laptops")
    db.add(category)
    shop = Shop(name="Fresh", slug="scan-fresh", base_url="https://fresh.test", domain="fresh.test")
    user = User(email="scan-fresh@example.com", password_hash="x")
    db.add_all([shop, user])
    db.flush()
    user.categories.append(category)
    product = Product(catalog_key="fresh-1", name="Fresh laptop", category_id=category.id)
    db.add(product)
    db.flush()
    db.add(ProductOffer(
        product_id=product.id, shop_id=shop.id, external_id="f1", price=Decimal("900"),
        currency="TND", product_url="https://fresh.test/1-laptop.html", availability="in_stock",
        last_checked_at=datetime.now(UTC) - timedelta(hours=1),
    ))
    job = ScrapeJob(user_id=user.id, status=JobStatus.RUNNING)
    db.add(job)
    db.flush()
    db.add(ShopTask(job_id=job.id, shop_id=shop.id))
    db.flush()
    received: list[ScanOptions] = []

    class NothingNew:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def products(self):
            return []

        def offers(self):
            return []

    def factory(_slug, options):
        received.append(options)
        return NothingNew()

    run_scan_job(job.id, session=db, adapter_factory=factory)

    assert "https://fresh.test/1-laptop.html" in received[0].skip_urls
    assert "pc portable" in received[0].prefer_keywords
    db.expire_all()
    task = db.scalar(select(ShopTask).where(ShopTask.job_id == job.id))
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 1
    assert task.error_message is None


def test_progress_reports_each_product_and_skips():
    events = []
    handler, _ = _site([("/p/1-laptop.html", ""), ("/p/2-laptop.html", "")])

    _collect(handler, on_progress=lambda kind, detail: events.append(kind))

    assert events == ["plan", "product", "product"]
