"""A live search reads the shop's own search results, never unrelated products.

Every test uses a fake PrestaShop site (httpx.MockTransport); nothing reaches a real shop.
"""

import httpx
import pytest

import scripts.adapters.web_catalog as web_catalog
from scripts.adapters.spacenet import SpaceNetAdapter
from scripts.adapters.tunisianet import TunisianetAdapter
from scripts.adapters.web_catalog import WebCatalogAdapter, product_links

BASE = "https://www.tunisianet.com.tn"
QUERY = "programming laptop rtx 4060"
SITEMAP_PRODUCTS = [
    "/a/1-gomme-blanche.html",
    "/b/2-poele-antiadhesive.html",
    "/c/3-pc-portable-msi-rtx-4060.html",
    "/c/4-pc-portable-asus-rtx-2050.html",
    "/d/5-lisseur-cheveux.html",
    "/e/6-laptop-lenovo-rtx-4060-gaming.html",
]


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr(web_catalog.time, "sleep", lambda _s: None)


def _page(name: str) -> str:
    return f"""<html><head><script type="application/ld+json">{{
      "@type":"Product","name":"{name}","sku":"{name}",
      "offers":{{"price":"999","priceCurrency":"TND","availability":"https://schema.org/InStock"}}
    }}</script></head><body></body></html>"""


def _site(*, results: list[str] | None, robots: str = "", sitemap: list[str] = SITEMAP_PRODUCTS):
    """results: product paths on the search page (None: the search page is a 404)."""
    calls: list[str] = []
    xml = "".join(f"<url><loc>{BASE}{p}</loc></url>" for p in sitemap)

    def handler(request):
        path = request.url.path
        calls.append(path + (f"?{request.url.query.decode()}" if request.url.query else ""))
        if path == "/robots.txt":
            return httpx.Response(200, text=f"User-agent: *\n{robots}\nSitemap: {BASE}/products.xml\n")
        if path == "/products.xml":
            return httpx.Response(200, content=f"<urlset>{xml}</urlset>")
        if path == "/recherche":
            if results is None:
                return httpx.Response(404)
            links = "".join(f'<a href="{BASE}{p}#/1-color-red">x</a><a href="/12-category">c</a>' for p in results)
            return httpx.Response(200, text=f"<html><body>{links}</body></html>")
        if path.endswith(".html"):
            return httpx.Response(200, text=_page(path.rsplit("/", 1)[-1]))
        return httpx.Response(404)

    return handler, calls


def _read(adapter_class, handler, **options):
    adapter = adapter_class(transport=httpx.MockTransport(handler), delay_seconds=0, **options)
    try:
        return adapter.products()
    finally:
        adapter.close()


def _search(handler, adapter_class=TunisianetAdapter, **options):
    words = ("programming", "laptop", "rtx", "4060")
    return _read(adapter_class, handler, search_query=QUERY, prefer_keywords=words, **options)


def _product_calls(calls):
    return [c for c in calls if c.split("?")[0].endswith(".html")]


def test_product_links_keep_product_pages_only():
    html = (
        '<a href="/c/3-pc-portable.html#/1-x">a</a><a href="/12-category">b</a>'
        '<a href="/c/3-pc-portable.html">dup</a><a href="/c/4-y.html?x=1">q</a>'
        '<a href="https://evil.test/9-z.html">other host</a>'
    )
    assert product_links(html, BASE) == [
        f"{BASE}/c/3-pc-portable.html",
        "https://evil.test/9-z.html",
    ]


def test_search_job_reads_the_shop_search_page_and_only_its_products():
    handler, calls = _site(results=["/c/3-pc-portable-msi-rtx-4060.html", "/e/6-laptop-lenovo-rtx-4060-gaming.html"])

    products = _search(handler)

    assert "/recherche?controller=search&s=programming+laptop+rtx+4060" in calls
    assert sorted(_product_calls(calls)) == [
        "/c/3-pc-portable-msi-rtx-4060.html",
        "/e/6-laptop-lenovo-rtx-4060-gaming.html",
    ]
    assert "/products.xml" not in calls  # no sitemap walk
    assert len(products) == 2


def test_spacenet_has_a_search_page_too():
    handler, calls = _site(results=["/c/3-pc-portable-msi-rtx-4060.html"])
    adapter = SpaceNetAdapter(
        transport=httpx.MockTransport(handler), delay_seconds=0, search_query=QUERY, prefer_keywords=("rtx",)
    )
    adapter.base_url = BASE  # the fake site answers on one host
    try:
        assert len(adapter.products()) == 1
    finally:
        adapter.close()
    assert any(c.startswith("/recherche?") for c in calls)


def test_recently_read_search_results_are_skipped_without_a_sitemap_walk():
    handler, calls = _site(results=["/c/3-pc-portable-msi-rtx-4060.html"])

    products = _search(handler, skip_urls=frozenset({f"{BASE}/c/3-pc-portable-msi-rtx-4060.html"}))

    assert products == [] and _product_calls(calls) == [] and "/products.xml" not in calls


def test_fallback_reads_only_keyword_matching_slugs_when_the_search_page_fails():
    handler, calls = _site(results=None)

    products = _search(handler)

    assert sorted(_product_calls(calls)) == [
        "/c/3-pc-portable-msi-rtx-4060.html",
        "/c/4-pc-portable-asus-rtx-2050.html",
        "/e/6-laptop-lenovo-rtx-4060-gaming.html",
    ]
    assert len(products) == 3


def test_fallback_when_the_search_page_lists_no_product():
    handler, calls = _site(results=[])

    _search(handler)

    assert "/products.xml" in calls
    assert all("gomme" not in c and "poele" not in c and "lisseur" not in c for c in calls)


def test_fallback_when_robots_disallows_the_search_page():
    handler, calls = _site(results=["/a/1-gomme-blanche.html"], robots="Disallow: /recherche")

    _search(handler)

    assert not any(c.startswith("/recherche") for c in calls)
    assert _product_calls(calls) and all("gomme" not in c for c in calls)


def test_search_job_with_only_generic_words_reads_nothing_unrelated():
    handler, calls = _site(results=None)

    products = _read(
        TunisianetAdapter, handler, search_query="the best new", prefer_keywords=("the", "best", "new")
    )

    assert products == [] and _product_calls(calls) == []


def test_shop_without_search_page_uses_the_filtered_sitemap_walk():
    handler, calls = _site(results=["/a/1-gomme-blanche.html"])
    assert WebCatalogAdapter.search_path is None

    _read(
        WebCatalogAdapter, handler, shop_slug="x", base_url=BASE,
        search_query=QUERY, prefer_keywords=("laptop", "rtx", "4060"),
    )

    assert not any(c.startswith("/recherche") for c in calls)
    assert all("gomme" not in c for c in calls)


def test_first_scan_is_unchanged_and_never_uses_the_search_page():
    handler, calls = _site(results=["/a/1-gomme-blanche.html"])

    products = _read(TunisianetAdapter, handler, max_pages=10, prefer_keywords=("rtx",))

    assert not any(c.startswith("/recherche") for c in calls)
    assert len(products) == len(SITEMAP_PRODUCTS)  # unrelated products still fill a first scan
    assert _product_calls(calls)[:2] == [
        "/c/3-pc-portable-msi-rtx-4060.html",
        "/c/4-pc-portable-asus-rtx-2050.html",
    ]
