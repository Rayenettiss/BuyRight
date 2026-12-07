from decimal import Decimal

import httpx
import pytest

from scripts.adapters.electro_tounes import ElectroTounesAdapter
from scripts.adapters.mytek import MytekAdapter
from scripts.adapters.spacenet import SpaceNetAdapter
from scripts.adapters.tunisianet import TunisianetAdapter
from scripts.adapters.web_catalog import CollectionError, _category, parse_product_page
from scripts.adapters.wiki import WikiAdapter

SITEMAP_ADAPTERS = [TunisianetAdapter, SpaceNetAdapter, ElectroTounesAdapter]


def _product(name="Laptop Dell", sku="SKU-1", price="2 199,000", image="/img/laptop.jpg"):
    image_tag = f'<meta property="og:image" content="{image}">' if image else ""
    price_tag = f'<meta property="product:price:amount" content="{price}">' if price else ""
    return f"""<!doctype html><html><head><title>{name}</title>
      <script type="application/ld+json">{{
        "@context":"https://schema.org", "@type":"Product", "name":"{name}",
        "sku":"{sku}", "brand":{{"@type":"Brand","name":"Dell"}},
        "description":"Intel Core i5, 8 Go RAM, 512 GB SSD",
        "offers":{{"@type":"Offer","price":"{price or ''}","priceCurrency":"TND","availability":"https://schema.org/InStock"}}
      }}</script>{image_tag}{price_tag}</head><body>page</body></html>"""


@pytest.mark.parametrize("adapter_cls", SITEMAP_ADAPTERS)
def test_extracts_products_offers_and_paginates_sitemap_index(adapter_cls):
    config = adapter_cls()
    base = config.base_url
    config.close()
    calls = []

    def handler(request):
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=f"User-agent: *\nDisallow: /private\nSitemap: {base}/sitemap-index.xml\n")
        if request.url.path == "/sitemap-index.xml":
            return httpx.Response(200, content=f"""<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
              <sitemap><loc>{base}/sitemap-products-a.xml</loc></sitemap><sitemap><loc>{base}/sitemap-products-b.xml</loc></sitemap></sitemapindex>""")
        if request.url.path == "/sitemap-products-a.xml":
            return httpx.Response(200, content=f"<urlset><url><loc>{base}/product/laptop-1</loc></url></urlset>")
        if request.url.path == "/sitemap-products-b.xml":
            return httpx.Response(200, content=f"<urlset><url><loc>{base}/product/laptop-1</loc></url><url><loc>{base}/product/laptop-2</loc></url></urlset>")
        if request.url.path == "/product/laptop-1":
            return httpx.Response(200, text=_product())
        if request.url.path == "/product/laptop-2":
            # Duplicate product identity, distinct URL; product deduplicates,
            # while the offers remain independently addressable by SKU.
            return httpx.Response(200, text=_product(sku="SKU-2", image=""))
        return httpx.Response(404)

    adapter = adapter_cls(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        products, offers = adapter.products(), adapter.offers()
    finally:
        adapter.close()

    assert len(products) == 1
    assert products[0].name == "Laptop Dell"
    assert products[0].image_url == f"{base}/img/laptop.jpg"
    assert products[0].specifications["ram_gb"] == 8
    assert len(offers) == 2
    assert offers[0].price == Decimal("2199.000")
    assert offers[0].currency == "TND"
    assert offers[0].availability == "in_stock"
    assert calls.count(f"{base}/product/laptop-1") == 1


@pytest.mark.parametrize("adapter_cls", SITEMAP_ADAPTERS)
def test_missing_price_keeps_product_but_omits_offer(adapter_cls):
    result = parse_product_page(_product(price="", image=""), "https://shop.test/item", adapter_cls.__name__.lower())
    assert result is not None
    product, offer = result
    assert product.image_url is None
    assert offer is None


def test_extracts_microdata_when_jsonld_is_absent():
    html = """<html><head><title>Acme Laptop</title>
      <meta itemprop="price" content="1 299,000">
      <meta itemprop="priceCurrency" content="TND"></head><body>
      <h1 itemprop="name">Acme Laptop 8GB RAM</h1>
      <img itemprop="image" src="/images/acme.jpg">
      <link itemprop="availability" href="https://schema.org/InStock">
      </body></html>"""
    product, offer = parse_product_page(html, "https://shop.test/product/acme", "shop")
    assert product.name == "Acme Laptop 8GB RAM"
    assert product.image_url == "https://shop.test/images/acme.jpg"
    assert product.specifications["ram_gb"] == 8
    assert offer.price == Decimal("1299.000")
    assert offer.currency == "TND"
    assert offer.availability == "in_stock"


def _wiki_product(product_id, name, price, image, stock=True):
    return {
        "id": product_id,
        "name": name,
        "sku": f"WIKI-{product_id}",
        "permalink": f"https://wiki.tn/product/{product_id}",
        "short_description": "Laptop Intel Core i5, 16GB RAM, 512GB SSD",
        "prices": {"price": price, "currency_code": "TND", "currency_minor_unit": 3},
        "is_in_stock": stock,
        "stock_availability": {"class": "in-stock" if stock else "out-of-stock"},
        "images": [{"src": image, "alt": name}] if image else [],
        "brands": [{"name": "Acme"}],
        "categories": [{"name": "Ordinateur portable"}],
        "attributes": [{"name": "RAM", "terms": [{"name": "16 GB"}]}],
    }


def test_wiki_public_store_api_extracts_and_paginates():
    calls = []

    def handler(request):
        calls.append(request.url)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if request.url.path == "/wp-json/wc/store/v1/products":
            if request.url.params.get("page") == "1":
                return httpx.Response(
                    200,
                    json=[_wiki_product(101, "Acme Laptop A", "1299000", "https://wiki.tn/a.jpg")],
                    headers={"X-WP-TotalPages": "2"},
                )
            return httpx.Response(
                200,
                json=[_wiki_product(102, "Acme Laptop B", "1499000", "", stock=False)],
                headers={"X-WP-TotalPages": "2"},
            )
        pytest.fail(f"Unexpected request: {request.url}")

    adapter = WikiAdapter(max_pages=5, transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        products, offers = adapter.products(), adapter.offers()
    finally:
        adapter.close()

    assert len(products) == len(offers) == 2
    assert products[0].brand == "Acme"
    assert products[0].category == "Laptops"
    assert products[0].image_url == "https://wiki.tn/a.jpg"
    assert products[0].specifications["RAM"] == "16 GB"
    assert offers[0].price == Decimal("1299.000")
    assert offers[0].currency == "TND"
    assert offers[0].availability == "in_stock"
    assert offers[1].availability == "unavailable"
    assert [call.params.get("page") for call in calls if call.path.endswith("/products")] == ["1", "2"]


def test_wiki_store_api_denial_from_robots_fails_closed():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /wp-json/\n")
        pytest.fail(f"Robots-disallowed API was requested: {request.url}")

    adapter = WikiAdapter(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        with pytest.raises(CollectionError, match="disallowed by robots.txt"):
            adapter.products()
    finally:
        adapter.close()


def test_wiki_cloudflare_robots_403_stops_before_store_api():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(403, text="Cloudflare challenge")
        pytest.fail(f"Robots failure must stop collection: {request.url}")

    adapter = WikiAdapter(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        with pytest.raises(CollectionError, match="Cannot verify robots.txt.*403"):
            adapter.products()
    finally:
        adapter.close()


def test_wiki_store_api_403_is_reported_without_fallback():
    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if request.url.path == "/wp-json/wc/store/v1/products":
            return httpx.Response(403, text="forbidden")
        pytest.fail(f"Unexpected fallback request: {request.url}")

    adapter = WikiAdapter(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        with pytest.raises(CollectionError, match="HTTP 403"):
            adapter.products()
    finally:
        adapter.close()


def test_mytek_product_sitemap_403_is_not_bypassed():
    config = MytekAdapter()
    base = config.base_url
    config.close()
    requested = []

    def handler(request):
        requested.append(request.url.path)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=f"User-agent: *\nSitemap: {base}/sitemap-index.xml\n")
        if request.url.path == "/sitemap-index.xml":
            return httpx.Response(200, content=f"<sitemapindex><sitemap><loc>{base}/sitemap_products.xml</loc></sitemap></sitemapindex>")
        if request.url.path == "/sitemap_products.xml":
            return httpx.Response(403, text="Cloudflare challenge")
        pytest.fail(f"Unexpected fallback or challenge-bypass request: {request.url}")

    adapter = MytekAdapter(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        with pytest.raises(CollectionError, match="HTTP 403"):
            adapter.products()
    finally:
        adapter.close()
    assert requested == ["/robots.txt", "/sitemap-index.xml", "/sitemap_products.xml"]


@pytest.mark.parametrize("html", ["", "<html><script type='application/ld+json'>{bad json</script></html>", "<html><title>not a product</title></html>"])
def test_invalid_or_non_product_html_is_ignored(html):
    assert parse_product_page(html, "https://shop.test/item", "shop") is None


@pytest.mark.parametrize("adapter_cls", [TunisianetAdapter, SpaceNetAdapter, ElectroTounesAdapter])
def test_robots_denial_skips_product_page(adapter_cls):
    config = adapter_cls()
    base = config.base_url
    config.close()

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=f"User-agent: *\nDisallow: /product/\nSitemap: {base}/sitemap.xml\n")
        if request.url.path == "/sitemap.xml":
            return httpx.Response(200, content=f"<urlset><url><loc>{base}/product/denied</loc></url></urlset>")
        pytest.fail(f"robots-disallowed URL was requested: {request.url}")

    adapter = adapter_cls(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        assert adapter.products() == []
    finally:
        adapter.close()


@pytest.mark.parametrize("adapter_cls", [TunisianetAdapter, SpaceNetAdapter, ElectroTounesAdapter])
def test_network_failure_fetching_robots_fails_closed(adapter_cls):
    def handler(_request):
        raise httpx.ConnectError("offline")

    adapter = adapter_cls(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        with pytest.raises(CollectionError, match="Cannot verify robots.txt"):
            adapter.products()
    finally:
        adapter.close()


@pytest.mark.parametrize("adapter_cls", [SpaceNetAdapter, ElectroTounesAdapter])
@pytest.mark.parametrize("status", [403, 429])
def test_shop_refusal_stops_collection(adapter_cls, status):
    config = adapter_cls()
    base = config.base_url
    config.close()

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=f"User-agent: *\nSitemap: {base}/products.xml\n")
        if request.url.path == "/products.xml":
            return httpx.Response(status)
        pytest.fail(f"Collection must stop after HTTP {status}: {request.url}")

    adapter = adapter_cls(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        with pytest.raises(CollectionError, match=f"HTTP {status}"):
            adapter.products()
    finally:
        adapter.close()


def test_spacenet_honors_published_crawl_delay(monkeypatch):
    import scripts.adapters.web_catalog as web_catalog

    sleeps = []
    monkeypatch.setattr(web_catalog.time, "sleep", sleeps.append)

    def handler(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(
                200,
                text="User-agent: *\nCrawl-delay: 10\nSitemap: https://spacenet.tn/products.xml\n",
            )
        if request.url.path == "/products.xml":
            return httpx.Response(200, content="<urlset />")
        pytest.fail(f"Unexpected request: {request.url}")

    adapter = SpaceNetAdapter(transport=httpx.MockTransport(handler), delay_seconds=0)
    try:
        assert adapter.products() == []
        assert adapter._crawl_delay == 10
        assert sleeps and all(delay > 0 for delay in sleeps)
    finally:
        adapter.close()


@pytest.mark.parametrize(
    ("value", "text", "expected"),
    [
        (None, "Toner HP 05A", "Printer Consumables"),
        (None, "Cartouche imprimante HP", "Printer Consumables"),
        (None, "Consommable laser", "Printer Consumables"),
        (None, "Processeur Intel Core i5-650", "Processors"),
        (None, "AMD Ryzen 7 5800X", "Processors"),
        (None, "CPU Intel Core i7", "Processors"),
        (None, "Carte graphique NVIDIA RTX 4060", "Graphics Cards"),
        (None, "GeForce RTX 4070", "Graphics Cards"),
        (None, "GPU Radeon RX 7800", "Graphics Cards"),
        (None, "Laptop Dell notebook", "Laptops"),
        (None, "Ordinateur portable Dell", "Laptops"),
        (None, "Desktop PC de bureau", "Desktop PCs"),
        (None, "Souris Filaire Discovery DMS-982", "Peripherals"),
        (None, "Clavier mécanique Logitech", "Peripherals"),
        (None, "Webcam headset casque", "Peripherals"),
        (None, "Onduleur In Line Guardian 800 AP", "Power Protection"),
        (None, "UPS alimentation secourue", "Power Protection"),
        (None, "Smartphone Samsung Galaxy", "Smartphones"),
        (None, "Téléphone iPhone", "Smartphones"),
        (None, "Tablette Android", "Tablets"),
        (None, "Apple iPad", "Tablets"),
        (None, "Écran Samsung 27 pouces", "Monitors"),
        (None, "Monitor Dell", "Monitors"),
        (None, "Imprimante HP LaserJet", "Printers"),
        (None, "TV TCL 65C6K QLED", "TVs"),
        (None, "Téléviseur OLED Mini LED", "TVs"),
        (None, "Réfrigérateur frigo", "Refrigerators"),
        (None, "Lave-linge", "Washing Machines"),
        (None, "Machine à laver", "Washing Machines"),
        (None, "PlayStation 5 Xbox console", "Gaming Consoles"),
        ("Téléviseurs", "TCL 65C6K", "TVs"),
        ("Catégorie: Processeur", "Intel Core i5", "Processors"),
        (None, "USB-C cable", "Accessories"),
    ],
)
def test_category_classifies_products(value, text, expected):
    assert _category(value, text) == expected


@pytest.mark.parametrize(
    "url",
    [
        "https://www.tunisianet.com.tn/onduleur/2408-inform-guardian-800-ap.html",
        "https://shop.test/products/ups-guardian-800-ap",
        "https://shop.test/alimentation-secourue/guardian-800-ap",
        "https://shop.test/alimentation_secourue/guardian-800-ap",
    ],
)
def test_category_uses_power_protection_url_keywords(url):
    assert _category(None, "Inform Guardian 800 AP", url) == "Power Protection"


def test_parse_product_page_uses_product_url_for_category():
    result = parse_product_page(
        _product("Inform Guardian 800 AP"),
        "https://www.tunisianet.com.tn/onduleur/2408-inform-guardian-800-ap.html",
        "tunisianet",
    )

    assert result is not None
    product, _offer = result
    assert product.category == "Power Protection"


def test_laptop_with_cpu_gpu_specs_is_not_misclassified():
    html = """<html><head><title>Laptop</title>
      <script type="application/ld+json">{"@type":"Product","name":"PC Portable ASUS ROG Strix G16",
      "description":"Intel Core i5, 16GB RAM, 512GB SSD, GeForce RTX 4060"}</script></head></html>"""
    product, _ = parse_product_page(html, "https://shop.test/1-laptop.html", "shop")
    assert product.category == "Laptops"
    assert product.specifications["ram_gb"] == 16
    assert product.specifications["storage"] == "512 GB SSD"
    assert "i5" in product.specifications["processor"]
    assert "4060" in product.specifications["gpu"]


def test_desktop_with_cpu_gpu_specs_is_not_misclassified():
    html = """<html><head><title>Desktop</title>
      <script type="application/ld+json">{"@type":"Product","name":"PC de bureau Gamer",
      "description":"AMD Ryzen 7, 32 Go RAM, 1 To SSD, Radeon RX 7800 XT"}</script></head></html>"""
    product, _ = parse_product_page(html, "https://shop.test/2-desktop.html", "shop")
    assert product.category == "Desktop PCs"
    assert product.specifications["ram_gb"] == 32
    assert product.specifications["storage"] == "1 TO SSD"
    assert "Ryzen 7" in product.specifications["processor"]
    assert "7800" in product.specifications["gpu"]


@pytest.mark.parametrize(
    ("name", "description", "expected_category"),
    [
        ("Intel Core i5-12400F", "Processeur 6 coeurs", "Processors"),
        ("AMD Ryzen 7 5800X", "CPU 8 coeurs", "Processors"),
        ("GeForce RTX 4060 8GB", "Carte graphique NVIDIA", "Graphics Cards"),
        ("Radeon RX 7600", "GPU AMD", "Graphics Cards"),
    ],
)
def test_standalone_cpu_gpu_components_keep_categories(name, description, expected_category):
    html = f"""<html><head><title>{name}</title>
      <script type="application/ld+json">{{"@type":"Product","name":"{name}","description":"{description}"}}</script></head></html>"""
    product, _ = parse_product_page(html, f"https://shop.test/9-{name.lower().replace(' ','-')}.html", "shop")
    assert product.category == expected_category


def test_specifications_extract_ram_and_storage_independently():
    html = """<html><head><title>Laptop</title>
      <script type="application/ld+json">{"@type":"Product","name":"Laptop Pro",
      "description":"Intel Core i7, 16 GB RAM, 512 GB SSD"}</script></head></html>"""
    product, _ = parse_product_page(html, "https://shop.test/3-laptop.html", "shop")
    assert product.specifications["ram_gb"] == 16
    assert product.specifications["storage"] == "512 GB SSD"
    assert product.specifications["storage"] != "16 GB SSD"


def test_specifications_support_french_units_and_hdd():
    html = """<html><head><title>Laptop</title>
      <script type="application/ld+json">{"@type":"Product","name":"Laptop Office",
      "description":"AMD Ryzen 5, 32 Go RAM, 1 To HDD"}</script></head></html>"""
    product, _ = parse_product_page(html, "https://shop.test/4-laptop.html", "shop")
    assert product.specifications["ram_gb"] == 32
    assert product.specifications["storage"] == "1 TO HDD"


def test_specifications_support_apple_and_nvidia():
    html = """<html><head><title>Mac</title>
      <script type="application/ld+json">{"@type":"Product","name":"MacBook Pro Apple M3 Pro",
      "description":"16 Go RAM, 1 To SSD, NVIDIA GeForce RTX 4090"}</script></head></html>"""
    product, _ = parse_product_page(html, "https://shop.test/5-macbook.html", "shop")
    assert product.specifications["ram_gb"] == 16
    assert product.specifications["storage"] == "1 TO SSD"
    assert "Apple M3 Pro" in product.specifications["processor"]
    assert "4090" in product.specifications["gpu"]


def test_specifications_absent_storage_does_not_fallback_to_ram():
    html = """<html><head><title>Laptop</title>
      <script type="application/ld+json">{"@type":"Product","name":"Laptop Basic",
      "description":"Intel Core i5, 8 Go RAM"}</script></head></html>"""
    product, _ = parse_product_page(html, "https://shop.test/6-laptop.html", "shop")
    assert product.specifications["ram_gb"] == 8
    assert "storage" not in product.specifications


def test_fallback_accepts_realistic_product_page_without_jsonld():
    html = """<html><head><title>ASUS Laptop</title>
      <meta property="og:image" content="/img/p.jpg"></head>
      <body><h1>ASUS Laptop</h1><div>Prix 2 999 TND Ajouter au panier</div></body></html>"""
    product, offer = parse_product_page(html, "https://www.tunisianet.com.tn/pc-portable/123-asus-laptop.html", "tunisianet")
    assert product is not None
    assert product.name == "ASUS Laptop"
    assert offer is None


def test_fallback_rejects_category_like_page_without_product_cues():
    html = """<html><head><title>PC portable</title>
      <meta property="og:image" content="/img/cat.jpg"></head>
      <body><h1>PC portable</h1><p>Découvrez nos catégories</p></body></html>"""
    assert parse_product_page(html, "https://www.tunisianet.com.tn/301-pc-portable-tunisie.html", "tunisianet") is None
