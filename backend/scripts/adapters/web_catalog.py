"""Small, conservative HTTP/Schema.org collector shared by shop adapters.

It starts from a shop's published robots.txt sitemap declarations, obeys the
site's robots rules for every subsequent request, and fails closed when the
policy file cannot be fetched. It does not execute JavaScript or evade blocks.
"""
from __future__ import annotations

import json
import logging
import os
import re
import ssl
import time
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from scripts.adapters.base import CatalogOffer, CatalogProduct

USER_AGENT = "BuyRightCatalogBot/1.0 (+https://github.com/Rayenettiss/BuyRight)"
logger = logging.getLogger(__name__)
MAX_SITEMAPS = 20
MAX_PRODUCT_PAGES = 250


class CollectionError(RuntimeError):
    """A site could not be safely or reliably collected."""


class _PageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.jsonld: list[str] = []
        self.meta: dict[str, str] = {}
        self.microdata: dict[str, str] = {}
        self.links: list[tuple[str, str]] = []
        self._script = False
        self._script_type = ""
        self._script_data: list[str] = []
        self._text_target: str | None = None
        self._text_parts: list[str] = []
        self.title = ""
        self.h1 = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self._script = True
            self._script_type = attrs.get("type", "").casefold()
            self._script_data = []
        elif tag == "meta":
            key = attrs.get("property") or attrs.get("name") or attrs.get("itemprop")
            value = attrs.get("content")
            if key and value:
                self.meta[key.casefold()] = value.strip()
                if attrs.get("itemprop"):
                    self.microdata[attrs["itemprop"].casefold()] = value.strip()
        elif attrs.get("itemprop"):
            key = attrs["itemprop"].casefold()
            value = attrs.get("content") or attrs.get("href") or attrs.get("src")
            if value:
                self.microdata[key] = value.strip()
            else:
                self._text_target = key
                self._text_parts = []
        elif tag == "link" and attrs.get("href"):
            self.links.append((attrs.get("rel", "").casefold(), attrs["href"]))
        elif tag in ("title", "h1"):
            self._text_target = tag
            self._text_parts = []

    def handle_data(self, data):
        if self._script:
            self._script_data.append(data)
        elif self._text_target:
            self._text_parts.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._script:
            if "ld+json" in self._script_type:
                self.jsonld.append("".join(self._script_data))
            self._script = False
        if self._text_target and tag in ("title", "h1"):
            value = re.sub(r"\s+", " ", " ".join(self._text_parts)).strip()
            setattr(self, tag, value)
            self._text_target = None
        elif self._text_target and tag not in ("title", "h1") and self._text_target not in ("title", "h1"):
            self.microdata[self._text_target] = re.sub(r"\s+", " ", " ".join(self._text_parts)).strip()
            self._text_target = None


def _flatten_jsonld(node):
    if isinstance(node, dict):
        graph = node.get("@graph")
        if isinstance(graph, list):
            for item in graph:
                yield from _flatten_jsonld(item)
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _flatten_jsonld(item)


def _text(value):
    if isinstance(value, dict):
        return _text(value.get("name") or value.get("@id") or "")
    if isinstance(value, list):
        return _text(value[0]) if value else ""
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _absolute_url(value, page_url):
    if isinstance(value, dict):
        value = value.get("url") or value.get("contentUrl") or value.get("@id")
    value = _text(value)
    if not value or value.startswith("data:"):
        return None
    return urljoin(page_url, value)


def _parse_price(value):
    if value is None:
        return None
    raw = re.sub(r"[^0-9,.\-]", "", str(value)).strip(".,")
    if not raw or not re.search(r"\d", raw):
        return None
    if "," in raw and "." in raw:
        decimal = "." if raw.rfind(".") > raw.rfind(",") else ","
        grouping = "," if decimal == "." else "."
        raw = raw.replace(grouping, "").replace(decimal, ".")
    elif "," in raw:
        head, tail = raw.rsplit(",", 1)
        decimal_comma = len(tail) in (1, 2) or (len(tail) == 3 and len(head) > 3)
        raw = raw.replace(",", "." if decimal_comma else "")
    elif raw.count(".") > 1:
        parts = raw.split(".")
        raw = "".join(parts[:-1]) + "." + parts[-1]
    try:
        price = Decimal(raw)
        return price if price >= 0 else None
    except InvalidOperation:
        return None


def _category(value, text, url=None):
    normalized_url = unquote(str(url or ""))
    combined = " ".join(str(part or "") for part in (value, text, normalized_url))
    normalized = unicodedata.normalize("NFKD", combined).casefold()
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    for pattern, category in (
        (r"toner|cartouche|consommable", "Printer Consumables"),
        (r"processeur|\bprocessors?\b|\bcpu\b|intel\s+core|amd\s+ryzen", "Processors"),
        (r"carte graphique|graphics cards?|geforce|radeon|\bgpu\b", "Graphics Cards"),
        (r"laptop|pc portable|notebook|ordinateur portable", "Laptops"),
        (r"desktop|pc de bureau|ordinateur de bureau", "Desktop PCs"),
        (r"souris|\bmouse\b|clavier|\bkeyboard\b|webcam|casque|headset|\bperipherals\b", "Peripherals"),
        (r"onduleur|\bups\b|alimentation[-_ ]secourue|power protection", "Power Protection"),
        (r"smartphone|telephone|iphone|samsung galaxy", "Smartphones"),
        (r"tablette|\btablets?\b|ipad", "Tablets"),
        (r"ecran|\bmonitors?\b|moniteur", "Monitors"),
        (r"imprimante|\bprinter\b", "Printers"),
        (r"televiseur|television|\btvs?\b|qled|oled|mini led", "TVs"),
        (r"refrigerateur|frigo|refrigerators?", "Refrigerators"),
        (r"lave[- ]linge|machine a laver|washing machines?", "Washing Machines"),
        (r"console|playstation|xbox|gaming consoles?", "Gaming Consoles"),
    ):
        if re.search(pattern, normalized):
            return category
    return "Accessories"

def _specifications(text, product):
    source = f"{text or ''} {_text(product.get('name'))}"
    specs = {}
    patterns = {
        "ram_gb": r"(?:RAM|mémoire vive|memory)\D{0,12}(\d{1,3})\s*(?:Go|GB)|\b(\d{1,3})\s*(?:Go|GB)\s*(?:RAM|DDR[345])",
        "storage": r"(\d+(?:[,.]\d+)?\s*(?:Go|GB|To|TB)\s*(?:SSD|HDD|NVMe)?)",
        "processor": r"\b(Intel\s+Core\s+(?:Ultra\s+)?[iI]?[3579][^,;|]{0,24}|AMD\s+Ryzen\s+[3579][^,;|]{0,20}|Apple\s+M[1-9](?:\s+(?:Pro|Max|Ultra))?)",
        "gpu": r"\b((?:NVIDIA\s+)?GeForce\s+(?:RTX|GTX)\s*\d{3,4}(?:\s*Ti)?|Radeon\s+(?:RX\s*)?\d{3,4})",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, source, re.I)
        if match:
            value = next((group for group in match.groups() if group), match.group(0))
            specs[key] = int(value) if key == "ram_gb" else value.strip()
    for prop in product.get("additionalProperty", []) or []:
        if isinstance(prop, dict):
            name, value = _text(prop.get("name")), _text(prop.get("value"))
            if name and value:
                specs[name] = value
    return specs or None


def parse_product_page(html: str, page_url: str, shop_slug: str):
    """Return normalized product/offer from JSON-LD or common OG metadata."""
    parser = _PageParser()
    try:
        parser.feed(html)
    except (ValueError, AssertionError):
        return None
    meta = parser.meta
    candidates = []
    for raw in parser.jsonld:
        try:
            candidates.extend(_flatten_jsonld(json.loads(raw)))
        except (ValueError, TypeError):
            continue
    product_data = next(
        (item for item in candidates if any("product" in _text(t).casefold() for t in (item.get("@type") if isinstance(item.get("@type"), list) else [item.get("@type")]))),
        {},
    )
    product_signal = bool(product_data) or bool(
        meta.get("product:price:amount")
        or parser.microdata.get("price")
        or parser.microdata.get("sku")
        or meta.get("og:type", "").casefold() == "product"
    )
    if not product_signal:
        product_signal = bool(
            parser.h1
            and (
                meta.get("og:image")
                or parser.microdata.get("image")
                or urlparse(page_url).path.casefold().endswith(".html")
            )
        )
    if not product_signal:
        return None
    name = (
        _text(product_data.get("name"))
        or meta.get("og:title")
        or meta.get("twitter:title")
        or parser.microdata.get("name")
        or parser.h1
        or parser.title
    )
    if not name:
        return None
    offer_data = product_data.get("offers") or {}
    if isinstance(offer_data, list):
        offer_data = offer_data[0] if offer_data else {}
    if not isinstance(offer_data, dict):
        offer_data = {}
    raw_price = (
        offer_data.get("price") or offer_data.get("lowPrice")
        or meta.get("product:price:amount") or parser.microdata.get("price")
    )
    price = _parse_price(raw_price)
    currency = _text(offer_data.get("priceCurrency") or meta.get("product:price:currency") or parser.microdata.get("pricecurrency") or "TND").upper()
    image = product_data.get("image") or meta.get("og:image") or meta.get("twitter:image") or parser.microdata.get("image")
    if isinstance(image, list):
        image = image[0] if image else None
    image_url = _absolute_url(image, page_url)
    brand = _text(product_data.get("brand") or parser.microdata.get("brand")) or None
    description = _text(product_data.get("description")) or meta.get("og:description") or parser.microdata.get("description") or None
    sku = _text(product_data.get("sku") or product_data.get("productID") or offer_data.get("sku") or parser.microdata.get("sku"))
    path_id = urlparse(page_url).path.rstrip("/").split("/")[-1]
    external_id = (sku or path_id or name)[:160]
    key_material = re.sub(r"[^a-z0-9]+", "-", f"{brand or ''}-{name}".casefold()).strip("-")
    source_key = key_material[:160] or external_id
    product = CatalogProduct(
        source_key=source_key,
        name=name[:200],
        brand=brand[:100] if brand else None,
        description=description,
        category=_category(product_data.get("category"), name, page_url),
        specifications=_specifications(description or "", {**product_data, "name": name}),
        image_url=image_url,
    )
    availability = _text(offer_data.get("availability") or parser.microdata.get("availability")).rsplit("/", 1)[-1].casefold()
    availability = {
        "instock": "in_stock", "limitedavailability": "in_stock",
        "outofstock": "unavailable", "discontinued": "unavailable",
        "preorder": "preorder", "presale": "preorder",
    }.get(availability, "unknown")
    offer = None
    if price is not None:
        offer = CatalogOffer(source_key, shop_slug, external_id, price, page_url, availability, currency)
    return product, offer


@dataclass
class WebCatalogAdapter:
    shop_slug: str
    base_url: str
    transport: httpx.BaseTransport | None = None
    timeout: float = 15.0
    max_pages: int = MAX_PRODUCT_PAGES
    delay_seconds: float = 1.0

    def __post_init__(self):
        # On Windows, Schannel trusts roots installed by system software such
        # as antivirus HTTPS inspection, while HTTPX's default certifi bundle
        # does not. Keep full certificate and hostname verification, using the
        # Windows trust store so Python follows the machine's configured trust.
        verify = ssl.create_default_context() if os.name == "nt" else True
        self._client = httpx.Client(
            transport=self.transport,
            timeout=httpx.Timeout(self.timeout),
            headers={"User-Agent": USER_AGENT},
            verify=verify,
            # Redirects are not followed automatically: every destination would
            # need its own robots check before an HTTP request is made.
            follow_redirects=False,
        )
        self._robots: RobotFileParser | None = None
        self._crawl_delay = 0.0
        self._last_request_at: float | None = None
        self._cache: tuple[list[CatalogProduct], list[CatalogOffer]] | None = None

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def _get(self, url):
        for attempt in range(3):
            try:
                request_delay = max(self.delay_seconds, self._crawl_delay)
                if self._last_request_at is not None and request_delay:
                    remaining = request_delay - (time.monotonic() - self._last_request_at)
                    if remaining > 0:
                        time.sleep(remaining)
                response = self._client.get(url)
                self._last_request_at = time.monotonic()
                if response.status_code in (403, 429):
                    raise CollectionError(
                        f"HTTP {response.status_code} refused collection for {url}; stopped"
                    )
                if response.status_code >= 500:
                    if attempt < 2:
                        time.sleep(min(0.5 * (2 ** attempt), 2))
                        continue
                response.raise_for_status()
                if not response.content:
                    if attempt < 2:
                        time.sleep(min(0.5 * (2 ** attempt), 2))
                        continue
                    raise CollectionError(f"Empty response for {url}")
                return response
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 429 or exc.response.status_code >= 500:
                    if attempt < 2:
                        time.sleep(min(0.5 * (2 ** attempt), 2))
                        continue
                raise CollectionError(f"Request failed for {url}: {exc}") from exc
            except httpx.RequestError as exc:
                if attempt == 2:
                    raise CollectionError(f"Request failed for {url}: {exc}") from exc
                time.sleep(min(0.5 * (2 ** attempt), 2))
        raise CollectionError(f"Request failed for {url}")

    def _load_robots(self):
        if self._robots is not None:
            return
        robots_url = urljoin(self.base_url, "/robots.txt")
        try:
            response = self._get(robots_url)
            self._robots = RobotFileParser(robots_url)
            self._robots.parse(response.text.splitlines())
            # urllib.robotparser does not expose Crawl-delay. Honor published
            # delays conservatively, including a wildcard crawl delay.
            delay = re.search(
                r"(?im)^\s*Crawl-delay\s*:\s*(\d+(?:\.\d+)?)\s*$",
                response.text,
            )
            if delay:
                self._crawl_delay = float(delay.group(1))
        except CollectionError as exc:
            raise CollectionError(f"Cannot verify robots.txt for {self.shop_slug}; collection stopped: {exc}") from exc

    def _allowed(self, url):
        self._load_robots()
        base = urlparse(self.base_url)
        target = urlparse(url)
        if target.scheme not in ("http", "https") or target.netloc.casefold() != base.netloc.casefold():
            return False
        return bool(self._robots.can_fetch(USER_AGENT, url))

    def _sitemap_urls(self):
        self._load_robots()
        urls = list(self._robots.site_maps() or [])
        if not urls:
            return []
        seen_maps, product_urls = set(), []
        while urls and len(seen_maps) < MAX_SITEMAPS:
            sitemap_url = urls.pop(0)
            if sitemap_url in seen_maps or not self._allowed(sitemap_url):
                continue
            seen_maps.add(sitemap_url)
            try:
                root = ET.fromstring(self._get(sitemap_url).content)
            except (ET.ParseError, CollectionError) as exc:
                if isinstance(exc, CollectionError) and any(
                    f"{status} " in str(exc) for status in (403, 429)
                ):
                    raise
                logger.warning("Skipping unavailable or invalid sitemap %s: %s", sitemap_url, exc)
                continue
            kind = root.tag.rsplit("}", 1)[-1]
            children = [
                (loc.text or "").strip()
                for loc in root.findall(".//{*}loc")
                if (loc.text or "").strip()
            ]
            if kind == "sitemapindex":
                # Product sitemaps should be traversed before category and CMS
                # maps so a bounded collection still reaches actual listings.
                children.sort(key=lambda value: ("product" not in value.casefold() and "produit" not in value.casefold(), value))
                urls[0:0] = children
            else:
                map_path = urlparse(sitemap_url).path.casefold()
                product_map = "product" in map_path or "produit" in map_path
                for child in children:
                    path = unquote(urlparse(child).path).casefold()
                    # Mixed PrestaShop sitemaps list storefront and category
                    # URLs first; product pages use a numeric id slug and .html.
                    looks_like_product = bool(re.search(r"(?:^|/)\d+-[^/]+\.html$", path))
                    if (product_map or looks_like_product) and child not in product_urls:
                        product_urls.append(child)
                        if len(product_urls) >= self.max_pages:
                            break
            if len(product_urls) >= self.max_pages:
                break
        return product_urls[: self.max_pages]

    def _collect(self):
        if self._cache is not None:
            return self._cache
        products, offers = {}, {}
        for url in self._sitemap_urls():
            if not self._allowed(url):
                continue
            try:
                response = self._get(url)
            except CollectionError as exc:
                if any(f"{status} " in str(exc) for status in (403, 429)):
                    raise
                logger.warning("Skipping unavailable product page %s: %s", url, exc)
                continue
            parsed = parse_product_page(response.text, str(response.url), self.shop_slug)
            if parsed:
                product, offer = parsed
                # Prefer a record with real details if the same product occurs
                # more than once in overlapping sitemap shards.
                previous = products.get(product.source_key)
                if previous is None or (not previous.image_url and product.image_url):
                    products[product.source_key] = product
                if offer is not None:
                    offers[(offer.shop_slug, offer.external_id)] = offer
        self._cache = (list(products.values()), list(offers.values()))
        return self._cache

    def products(self):
        return self._collect()[0]

    def offers(self):
        return self._collect()[1]
