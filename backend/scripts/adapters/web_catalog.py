"""Small, conservative HTTP/Schema.org collector shared by shop adapters.

It starts from a shop's published robots.txt sitemap declarations, obeys the
site's robots rules for every subsequent request, and fails closed when the
policy file cannot be fetched. It does not execute JavaScript or evade blocks.
"""
from __future__ import annotations

import gzip
import io
import json
import logging
import os
import re
import ssl
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import ClassVar
from urllib.parse import quote_plus, unquote, urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from scripts.adapters.base import CatalogOffer, CatalogProduct

USER_AGENT = "BuyRightCatalogBot/1.0 (+https://github.com/Rayenettiss/BuyRight)"
logger = logging.getLogger(__name__)
MAX_SITEMAPS = 20
MAX_PRODUCT_PAGES = 250
#: Product URLs read from the sitemaps before choosing which ones to fetch.
MAX_CANDIDATE_URLS = 5000
MAX_REDIRECTS = 3
#: Longest wait honoured from a Retry-After header, in seconds.
MAX_RETRY_AFTER = 60.0
#: Largest sitemap read once decompressed (the sitemap protocol limit).
MAX_SITEMAP_BYTES = 50 * 1024 * 1024
#: Usual sitemap locations, tried (if robots.txt allows) when robots.txt declares none.
DEFAULT_SITEMAPS = ("/sitemap.xml", "/sitemap_index.xml", "/1_index_sitemap.xml")
#: Product pages of a PrestaShop shop: a numeric id slug and .html.
PRODUCT_URL_RE = re.compile(r"(?:^|/)\d+-[^/]+\.html$")
#: Longest search text sent to a shop's own search page.
MAX_SEARCH_QUERY_CHARS = 100
#: Query words too generic to tell one product from another in a URL slug.
GENERIC_QUERY_WORDS = frozenset({
    "pour", "avec", "sans", "the", "and", "for", "with", "une", "des", "les", "plus",
    "new", "neuf", "neuve", "used", "best", "good", "cheap", "pas", "cher", "prix",
    "buy", "achat", "acheter", "product", "products", "produit", "produits",
    "programming", "programmation", "work", "travail", "home", "maison",
    "le", "la", "meilleur", "meilleure", "meilleurs", "meilleures", "bon", "bonne",
    "nouveau", "nouvelle", "school", "ecole", "student", "etudiant", "etudiante",
})
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "fr-TN,fr;q=0.9,en;q=0.8,ar;q=0.6",
}


class CollectionError(RuntimeError):
    """A site could not be safely or reliably collected."""


class RobotsUnavailable(CollectionError):
    """robots.txt could not be read, so the site is not read (fail closed)."""

    def __init__(self, message: str, *, refused: bool = False):
        super().__init__(message)
        #: True when the site answered 403/429 to the robots.txt request itself.
        self.refused = refused


class RedirectRefused(CollectionError):
    """A redirect to another site, or too many redirects."""


class AccessRefused(CollectionError):
    """The site refused the reader (HTTP 403, or a 429 that persists)."""


class CrawlDelayTooLong(CollectionError):
    """robots.txt asks for more time between pages than the caller accepts."""

@dataclass(frozen=True)
class PageCheck:
    """What one product page says now (see ``WebCatalogAdapter.check_page``).

    status: ``ok`` (the page answered; ``offer`` is None when no price was
    found), ``gone`` (404 or 410: the shop removed it), ``blocked`` (robots.txt,
    403 or 429: not checked, by politeness) or ``error`` (network, server).
    """

    status: str
    product: CatalogProduct | None = None
    offer: CatalogOffer | None = None
    detail: str = ""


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


class _LinkParser(HTMLParser):
    """The href of every <a> of a page, in order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.hrefs.append(href.strip())


def product_links(html: str, page_url: str) -> list[str]:
    """Product page URLs linked from a listing or search results page, in page order."""
    parser = _LinkParser()
    try:
        parser.feed(html)
    except (ValueError, AssertionError):
        return []
    links: dict[str, None] = {}
    for href in parser.hrefs:
        url = urldefrag(urljoin(page_url, href))[0]
        parts = urlparse(url)
        if parts.scheme in ("http", "https") and not parts.query and PRODUCT_URL_RE.search(unquote(parts.path)):
            links[url] = None
    return list(links)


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


#: Text patterns -> catalog category. Every target exists in seed_catalog's
#: categories, so no collected product is dropped for an unknown category.
#: Order matters for the generic fallback pass (dishwasher before washing machine...).
CATEGORY_PATTERNS = (
    (r"toner|cartouche|consommable", "Printer Consumables"),
    (r"lave[- ]vaisselle|dishwashers?", "Dishwashers"),
    (r"lave[- ]linge|machine a laver|seche[- ]linge|washing machines?", "Washing Machines"),
    (r"refrigerateur|frigo|congelateur|refrigerators?|freezers?", "Refrigerators"),
    (r"machine a cafe|cafetiere|expresso|espresso|coffee", "Coffee Machines"),
    (r"aspirateur|vacuum", "Vacuum Cleaners"),
    (r"micro[- ]?ondes|microwave|four electrique|mixeur|blender|robot (?:patissier|de cuisine|culinaire)|friteuse|air ?fryer|bouilloire|kettle|plaque de cuisson", "Kitchen Appliances"),
    # Laptops/Desktop PCs kept here for scan_runner.interest_keywords() extraction;
    # _category() classifies them earlier using structured form-factor rules.
    (r"laptop|pc portable|notebook|ordinateur portable|macbook|chromebook", "Laptops"),
    (r"desktop|pc de bureau|ordinateur de bureau|all[- ]in[- ]one|unite centrale", "Desktop PCs"),
    (r"souris|\bmouse\b|clavier|\bkeyboard\b|webcam|\bperipherals\b", "Peripherals"),
    (r"onduleur|\bups\b|alimentation[-_ ]secourue|power protection", "Power Protection"),
    (r"barre de son|soundbar|home ?cinema", "Home Cinema"),
    (r"manette|controller|volant gaming|gamepad|joystick", "Gaming Accessories"),
    (r"casque|ecouteurs?|earbuds|airpods|headphones?|headset|enceinte|haut[- ]parleur|speakers?|\baudio\b", "Audio"),
    (r"smartphone|telephone|iphone|samsung galaxy|redmi", "Smartphones"),
    (r"tablette|\btablets?\b|ipad", "Tablets"),
    (r"ecran|\bmonitors?\b|moniteur", "Monitors"),
    (r"imprimante|\bprinters?\b", "Printers"),
    (r"televiseur|television|\btvs?\b|qled|oled|mini led|smart tv", "TVs"),
    (r"console|playstation|xbox|nintendo switch|gaming consoles?", "Gaming Consoles"),
    # Components stay last (a laptop mentioning a CPU is a laptop); kept here so
    # scan_runner.interest_keywords() can still extract their search words.
    (r"processeur|\bprocessors?\b|\bcpu\b|intel\s+core|amd\s+ryzen", "Processors"),
    (r"carte graphique|graphics cards?|geforce|radeon|\bgpu\b", "Graphics Cards"),
)

# Whole-computer form factors. A laptop/desktop mentioning CPU/GPU specs is still a computer.
_LAPTOP_RE = re.compile(
    r"laptop|pc portable|notebook|ordinateur portable|macbook|chromebook|ultrabook|portable gamer",
    re.I,
)
_DESKTOP_RE = re.compile(
    r"\bdesktop\b|pc de bureau|ordinateur de bureau|all[- ]in[- ]one|unite centrale|tour pc|pc gamer|ordinateur fixe",
    re.I,
)
# Standalone component signals (category words / explicit component naming).
_PROCESSOR_COMPONENT_RE = re.compile(r"processeur|\bprocessors?\b|\bcpu\b", re.I)
_PROCESSOR_MODEL_RE = re.compile(
    r"\bintel\s+core\s+(?:ultra\s+)?[iI]?[3579]\b|\bamd\s+ryzen\s+[3579]\b|\bceleron\b|\bpentium\b|\bathlon\b",
    re.I,
)
_GPU_COMPONENT_RE = re.compile(r"carte graphique|graphics? cards?|\bgpu\b|\bvga\b", re.I)
_GPU_MODEL_RE = re.compile(
    r"\bgeforce\s+(?:rtx|gtx)\b|\bradeon\s+(?:rx\s*)?\d{3,4}\b|\bintel\s+arc\b",
    re.I,
)


def _norm_text(*parts: object) -> str:
    normalized = unicodedata.normalize("NFKD", " ".join(str(part or "") for part in parts)).casefold()
    return "".join(char for char in normalized if not unicodedata.combining(char))


def _category(value, text, url=None):
    normalized_url = unquote(str(url or ""))
    # Structured category and title carry the strongest intent; URL is used as a hint.
    primary = _norm_text(value, text)
    with_url = _norm_text(value, text, normalized_url)
    name_url = _norm_text(text, normalized_url)

    # 1) Whole computer form factor wins over CPU/GPU mentions in specs.
    if _LAPTOP_RE.search(primary) or _LAPTOP_RE.search(name_url):
        return "Laptops"
    if _DESKTOP_RE.search(primary) or _DESKTOP_RE.search(name_url):
        return "Desktop PCs"

    # 2) Standalone components (only when not a whole computer).
    has_processor_word = bool(_PROCESSOR_COMPONENT_RE.search(primary))
    has_gpu_word = bool(_GPU_COMPONENT_RE.search(primary))
    has_processor_model = bool(_PROCESSOR_MODEL_RE.search(primary))
    has_gpu_model = bool(_GPU_MODEL_RE.search(primary))
    if has_gpu_word or (has_gpu_model and not has_processor_word):
        return "Graphics Cards"
    if has_processor_word or (has_processor_model and not has_gpu_word):
        return "Processors"

    # 3) Other categories (URL may help, e.g. /onduleur/).
    for pattern, category in CATEGORY_PATTERNS:
        if re.search(pattern, with_url):
            return category
    return "Accessories"

_SIZE = r"(?:Go|GB|To|TB)"
_RAM_CTX = r"(?:ram|m[eé]moire(?:\s+vive)?|memory|lpddr\d{0,2}|ddr\d)"
_STORAGE_MEDIUM = r"(?:m\.?\s*2\s+)?(?:nvme|ssd|hdd|sshd|disque\s+dur)(?:\s+(?:nvme|ssd|hdd|sshd))*"


def _specifications(text, product):
    source = _norm_text(f"{text or ''} {_text(product.get('name'))}")
    raw_source = f"{text or ''} {_text(product.get('name'))}"
    specs = {}
    # RAM: explicit RAM/DDR/LPDDR context only (never treat a plain disk size as RAM).
    ram_patterns = (
        rf"\b(\d{{1,3}})\s*{_SIZE}\s*(?:de\s+)?{_RAM_CTX}\b",          # 16 GB RAM / 16 Go DDR4
        rf"\b{_RAM_CTX}\D{{0,12}}?(\d{{1,3}})\s*{_SIZE}\b",             # RAM 16GB / DDR4 16 Go
    )
    for pattern in ram_patterns:
        for match in re.finditer(pattern, source, re.I):
            value = int(match.group(1))
            # Guard: ignore sizes that are actually storage (e.g. "RAM ... 512 GB SSD" bad window).
            tail = source[match.end(): match.end() + 20]
            if re.match(r"\s*(?:nvme|ssd|hdd|sshd|m\.?\s*2)", tail, re.I):
                continue
            specs["ram_gb"] = value
            break
        if "ram_gb" in specs:
            break

    # Storage: require an explicit storage medium (SSD/HDD/NVMe/SSHD) or disk keyword.
    storage = re.search(
        rf"\b(\d+(?:[.,]\d+)?)\s*({_SIZE})\s*((?:m\.?\s*2\s+)?(?:nvme|ssd|hdd|sshd)(?:\s+(?:nvme|ssd|hdd|sshd))*)\b",
        raw_source,
        re.I,
    )
    if not storage:
        storage = re.search(
            rf"\b(?:stockage|disque(?:\s+dur)?|storage)\D{{0,16}}(\d+(?:[.,]\d+)?)\s*({_SIZE})(?:\s*((?:m\.?\s*2\s+)?(?:nvme|ssd|hdd|sshd)(?:\s+(?:nvme|ssd|hdd|sshd))*))?\b",
            raw_source,
            re.I,
        )
    if storage:
        amount = storage.group(1).replace(",", ".")
        raw_unit = storage.group(2)
        unit = raw_unit.upper()
        medium = (storage.group(3) or "").strip()
        medium = re.sub(r"\s+", " ", medium).upper().replace("M. 2", "M.2")
        specs["storage"] = f"{amount} {unit}{(' ' + medium) if medium else ''}".strip()

    # Processor / GPU (kept permissive; extracted from original-cased text).
    processor = re.search(
        r"\b(Intel\s+Core\s+(?:Ultra\s+)?[iI]?[3579][^,;|/]{0,30}|AMD\s+Ryzen\s+[3579][^,;|/]{0,30}|Apple\s+M[1-5](?:\s+(?:Pro|Max|Ultra))?)",
        raw_source,
        re.I,
    )
    if processor:
        specs["processor"] = re.sub(r"\s+", " ", processor.group(1)).strip(" -")

    gpu = re.search(
        r"\b((?:NVIDIA\s+)?GeForce\s+(?:RTX|GTX)\s*\d{3,4}(?:\s*(?:Ti|SUPER))?(?:\s+Max-?Q)?|Radeon\s+(?:RX\s*)?\d{3,4}[A-Z]*(?:\s*(?:XT|XTX))?)",
        raw_source,
        re.I,
    )
    if gpu:
        specs["gpu"] = re.sub(r"\s+", " ", gpu.group(1)).strip(" -")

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
        # Fallback for product pages missing structured schema: require a real product-like
        # HTML page (numeric id slug) with a title and image, plus a commerce/price cue.
        path = urlparse(page_url).path.casefold()
        has_image = bool(meta.get("og:image") or parser.microdata.get("image"))
        has_product_path = bool(re.search(r"(?:^|/)\d+-[^/]+\.html$", path))
        has_commerce_cue = bool(
            re.search(r"\b(?:tnd|prix|add[- ]?to[- ]?cart|ajouter(?:\s+au)?\s+panier|acheter|en stock|hors stock|rupture)\b", html, re.I)
            or meta.get("product:price:amount")
            or parser.microdata.get("price")
        )
        product_signal = bool(parser.h1 and has_image and has_product_path and has_commerce_cue)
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
    #: Stop fetching product pages after this many seconds and keep what was
    #: collected (None: no limit). A scan must finish in reasonable time.
    time_budget: float | None = None
    #: Words that make a product URL worth reading first (user's categories,
    #: wanted products). Matching URLs are fetched before the others.
    prefer_keywords: tuple[str, ...] = ()
    #: Product URLs not to fetch again (read recently, still in the catalog).
    skip_urls: frozenset[str] = field(default_factory=frozenset)
    #: Called as the collection goes: ("plan", n URLs to read), ("product",
    #: (product, offer or None)), ("skipped", (url, reason)), ("stopped", reason).
    on_progress: Callable[[str, object], None] | None = None
    #: Limits a quick check may lower: sitemaps read, longest Retry-After waited
    #: for, and the longest robots.txt Crawl-delay accepted (None: any).
    max_sitemaps: int = MAX_SITEMAPS
    max_retry_after: float = MAX_RETRY_AFTER
    max_crawl_delay: float | None = None
    #: What a live search looks for (empty: a first scan or a preload). When set
    #: the shop's own search page is used first if the adapter has a search_path,
    #: and the sitemap walk reads only URLs that mention a query word.
    search_query: str = ""
    #: The shop's search page, relative to base_url, with a {query} placeholder
    #: (None: the shop has none known).
    search_path: ClassVar[str | None] = None

    def __post_init__(self):
        # On Windows, Schannel trusts roots installed by system software such
        # as antivirus HTTPS inspection, while HTTPX's default certifi bundle
        # does not. Keep full certificate and hostname verification, using the
        # Windows trust store so Python follows the machine's configured trust.
        verify = ssl.create_default_context() if os.name == "nt" else True
        self._client = httpx.Client(
            transport=self.transport,
            timeout=httpx.Timeout(self.timeout),
            headers=HEADERS,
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

    def _wait_turn(self):
        request_delay = max(self.delay_seconds, self._crawl_delay)
        if self._last_request_at is not None and request_delay:
            remaining = request_delay - (time.monotonic() - self._last_request_at)
            if remaining > 0:
                time.sleep(remaining)

    @staticmethod
    def _retry_after(response) -> float | None:
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return max(0.0, float(value))
        except ValueError:
            try:
                return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError):
                return None

    def _get(self, url, *, check_robots: bool = True):
        """GET url politely: crawl delay, a few retries, same-site redirects only.

        429/503 honour Retry-After (up to max_retry_after) and slow the rest of
        the collection down; a 403, or a 429 that persists, stops the shop.
        Each redirect target is checked against robots.txt before it is fetched.
        """
        hops = 0
        attempt = 0
        while True:
            try:
                self._wait_turn()
                response = self._client.get(url)
                self._last_request_at = time.monotonic()
            except httpx.RequestError as exc:
                if attempt >= 2:
                    raise CollectionError(f"Request failed for {url}: {exc}") from exc
                attempt += 1
                time.sleep(min(0.5 * (2 ** attempt), 2))
                continue

            status = response.status_code
            if status in (301, 302, 303, 307, 308) and response.headers.get("location"):
                target = urljoin(url, response.headers["location"])
                hops += 1
                if hops > MAX_REDIRECTS or not self._same_site(target):
                    raise RedirectRefused(f"Redirect from {url} to {target} not followed")
                if check_robots and not self._allowed(target):
                    raise CollectionError(f"Redirect target {target} is disallowed by robots.txt")
                url = target
                continue
            if status == 403:
                raise AccessRefused(f"HTTP 403 refused collection for {url}; stopped")
            if status in (429, 503) or status >= 500:
                wait = self._retry_after(response)
                if attempt < 2 and (wait is None or wait <= self.max_retry_after):
                    attempt += 1
                    if status == 429:
                        # Asked to slow down: double the pace for the rest of the run.
                        self.delay_seconds = max(self.delay_seconds * 2, 2.0)
                    time.sleep(wait if wait is not None else min(0.5 * (2 ** attempt), 2))
                    continue
                if status == 429:
                    raise AccessRefused(f"HTTP 429 refused collection for {url}; stopped")
                raise CollectionError(f"Request failed for {url}: HTTP {status}")
            if status >= 400:
                raise CollectionError(f"Request failed for {url}: HTTP {status}")
            if not response.content:
                if attempt < 2:
                    attempt += 1
                    time.sleep(min(0.5 * (2 ** attempt), 2))
                    continue
                raise CollectionError(f"Empty response for {url}")
            return response

    def _same_site(self, url):
        base, target = urlparse(self.base_url), urlparse(url)
        strip = lambda host: host.casefold().removeprefix("www.")  # noqa: E731
        return target.scheme in ("http", "https") and strip(target.netloc) == strip(base.netloc)

    def _load_robots(self):
        if self._robots is not None:
            return
        robots_url = urljoin(self.base_url, "/robots.txt")
        try:
            response = self._get(robots_url, check_robots=False)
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
            self._robots = None
            raise RobotsUnavailable(
                f"Cannot verify robots.txt for {self.shop_slug}; collection stopped: {exc}",
                refused=isinstance(exc, AccessRefused),
            ) from exc
        if self.max_crawl_delay is not None and self._crawl_delay > self.max_crawl_delay:
            self._robots = None
            raise CrawlDelayTooLong(
                f"{self.shop_slug} asks for {self._crawl_delay:g} s between pages"
            )

    def can_read(self, url: str) -> bool:
        """Whether robots.txt lets this reader fetch url (reads robots.txt if needed)."""
        return self._allowed(url)

    def _allowed(self, url):
        self._load_robots()
        if not self._same_site(url):
            return False
        return bool(self._robots.can_fetch(USER_AGENT, url))

    def _sitemap_root(self, sitemap_url):
        content = self._get(sitemap_url).content
        if content[:2] == b"\x1f\x8b":  # .xml.gz served as a file
            # Bounded: a small file must not expand without limit.
            with gzip.GzipFile(fileobj=io.BytesIO(content)) as packed:
                content = packed.read(MAX_SITEMAP_BYTES + 1)
            if len(content) > MAX_SITEMAP_BYTES:
                raise CollectionError("Sitemap too large")
        return ET.fromstring(content)

    def _sitemap_entries(self) -> list[tuple[str, str]]:
        """(product URL, lastmod) from the sitemaps, up to MAX_CANDIDATE_URLS."""
        self._load_robots()
        urls = list(self._robots.site_maps() or [])
        if not urls:
            urls = [urljoin(self.base_url, path) for path in DEFAULT_SITEMAPS]
        seen_maps, entries, seen_urls = set(), [], set()
        while urls and len(seen_maps) < self.max_sitemaps:
            sitemap_url = urls.pop(0)
            if sitemap_url in seen_maps or not self._allowed(sitemap_url):
                continue
            seen_maps.add(sitemap_url)
            try:
                root = self._sitemap_root(sitemap_url)
            except (ET.ParseError, OSError, CollectionError) as exc:
                if isinstance(exc, CollectionError) and any(
                    f"{status} " in str(exc) for status in (403, 429)
                ):
                    raise
                logger.warning("Skipping unavailable or invalid sitemap %s: %s", sitemap_url, exc)
                continue
            kind = root.tag.rsplit("}", 1)[-1]
            if kind == "sitemapindex":
                children = [
                    (loc.text or "").strip()
                    for loc in root.findall(".//{*}loc")
                    if (loc.text or "").strip()
                ]
                # Product sitemaps first, so a bounded run reaches real listings.
                children.sort(key=lambda value: ("product" not in value.casefold() and "produit" not in value.casefold(), value))
                urls[0:0] = children
                continue
            map_path = urlparse(sitemap_url).path.casefold()
            product_map = "product" in map_path or "produit" in map_path
            for node in root.findall(".//{*}url"):
                loc = (node.findtext("{*}loc") or "").strip()
                if not loc or loc in seen_urls:
                    continue
                path = unquote(urlparse(loc).path).casefold()
                # Mixed PrestaShop sitemaps list storefront and category URLs
                # too; product pages use a numeric id slug and .html.
                looks_like_product = bool(re.search(r"(?:^|/)\d+-[^/]+\.html$", path))
                if product_map or looks_like_product:
                    seen_urls.add(loc)
                    entries.append((loc, (node.findtext("{*}lastmod") or "").strip()))
            if len(entries) >= MAX_CANDIDATE_URLS:
                break
        return entries[:MAX_CANDIDATE_URLS]

    @staticmethod
    def _slug_text(url: str) -> str:
        slug = unicodedata.normalize("NFKD", unquote(urlparse(url).path)).casefold()
        return "".join(c for c in slug if not unicodedata.combining(c)).replace("-", " ").replace("_", " ")

    def _url_priority(self, url: str) -> int:
        """How many preferred keywords a product URL mentions (accents ignored)."""
        if not self.prefer_keywords:
            return 0
        slug = self._slug_text(url)
        return sum(1 for word in self.prefer_keywords if word and word in slug)

    def _search_keywords(self) -> tuple[str, ...]:
        """Query words (3+ letters, not generic) a product URL must mention in a search."""
        return tuple(
            word for word in self.prefer_keywords if len(word) >= 3 and word not in GENERIC_QUERY_WORDS
        )

    def _sitemap_urls(self, *, only_matching: bool = False):
        """Product URLs to fetch: preferred ones first, then the most recent.

        With only_matching (a live search) a URL must mention a query word:
        unrelated products are never read to fill the quota.
        """
        entries = [(url, lastmod) for url, lastmod in self._sitemap_entries() if url not in self.skip_urls]
        if only_matching:
            words = self._search_keywords()
            entries = [e for e in entries if any(word in self._slug_text(e[0]) for word in words)]
        entries.sort(key=lambda item: item[1], reverse=True)  # newest lastmod first (stable)
        entries.sort(key=lambda item: self._url_priority(item[0]), reverse=True)
        return [url for url, _ in entries[: self.max_pages]]

    def _search_page_urls(self) -> list[str] | None:
        """Product URLs on the shop's own search results page.

        None when the shop has no known search page, robots.txt does not allow it,
        it cannot be read or it lists no product (the caller then walks the sitemap).
        An empty list means products were found but all were read recently.
        """
        query = " ".join(self.search_query.split())[:MAX_SEARCH_QUERY_CHARS]
        if not query or not self.search_path:
            return None
        url = urljoin(self.base_url, self.search_path.format(query=quote_plus(query)))
        if not self._allowed(url):
            logger.info("%s: search page disallowed by robots.txt", self.shop_slug)
            return None
        try:
            response = self._get(url)
        except CollectionError as exc:
            if any(f"{status} " in str(exc) for status in (403, 429)):
                raise
            logger.warning("Search page of %s unavailable: %s", self.shop_slug, exc)
            return None
        links = [u for u in product_links(response.text, str(response.url)) if self._same_site(u)]
        if not links:
            return None
        links = [u for u in links if u not in self.skip_urls]
        links.sort(key=self._url_priority, reverse=True)  # stable: the shop's order otherwise
        return links[: self.max_pages]

    def _candidate_urls(self):
        if not self.search_query:
            return self._sitemap_urls()
        found = self._search_page_urls()
        if found is not None:
            return found
        return self._sitemap_urls(only_matching=True)

    def _collect(self):
        if self._cache is not None:
            return self._cache
        products, offers = {}, {}
        started = time.monotonic()
        report = self.on_progress or (lambda _kind, _detail: None)
        urls = self._candidate_urls()
        report("plan", len(urls))
        for url in urls:
            if self.time_budget is not None and time.monotonic() - started > self.time_budget:
                logger.info("%s: time budget reached after %d products", self.shop_slug, len(offers))
                report("stopped", "time is up")
                break
            if not self._allowed(url):
                report("skipped", (url, "disallowed by robots.txt"))
                continue
            try:
                response = self._get(url)
            except CollectionError as exc:
                if any(f"{status} " in str(exc) for status in (403, 429)):
                    report("stopped", str(exc))
                    raise
                logger.warning("Skipping unavailable product page %s: %s", url, exc)
                report("skipped", (url, str(exc)))
                continue
            parsed = parse_product_page(response.text, str(response.url), self.shop_slug)
            if not parsed:
                report("skipped", (url, "not a product page"))
            if parsed:
                product, offer = parsed
                report("product", (product, offer))
                # Prefer a record with real details if the same product occurs
                # more than once in overlapping sitemap shards.
                previous = products.get(product.source_key)
                if previous is None or (not previous.image_url and product.image_url):
                    products[product.source_key] = product
                if offer is not None:
                    offers[(offer.shop_slug, offer.external_id)] = offer
        self._cache = (list(products.values()), list(offers.values()))
        return self._cache

    def robots_state(self) -> tuple[RobotFileParser | None, float]:
        """The parsed robots.txt (None if not read yet) and its crawl delay."""
        return self._robots, self._crawl_delay

    def use_robots(self, robots: RobotFileParser, crawl_delay: float) -> None:
        """Reuse a robots.txt read recently by another instance (no new request)."""
        self._robots, self._crawl_delay = robots, crawl_delay

    def check_page(self, url: str) -> PageCheck:
        """Read one product page now (robots.txt and the shop's pace still apply)."""
        try:
            if not self._allowed(url):
                return PageCheck("blocked", detail="disallowed by robots.txt")
            response = self._get(url)
        except CollectionError as exc:
            message = str(exc)
            if "HTTP 404" in message or "HTTP 410" in message:
                return PageCheck("gone", detail=message)
            if any(f"{status} " in message for status in (403, 429)):
                return PageCheck("blocked", detail=message)
            return PageCheck("error", detail=message)
        parsed = parse_product_page(response.text, str(response.url), self.shop_slug)
        if not parsed:
            if str(response.url) != url:
                # Sent somewhere else (home or category page): the product left.
                return PageCheck("gone", detail=f"redirected to {response.url}")
            return PageCheck("error", detail="the page could not be read as a product")
        product, offer = parsed
        return PageCheck("ok", product=product, offer=offer)

    def products(self):
        return self._collect()[0]

    def offers(self):
        return self._collect()[1]
