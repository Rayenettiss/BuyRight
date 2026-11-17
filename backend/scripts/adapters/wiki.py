"""Wiki Tunisia adapter using WooCommerce's public, read-only Store API."""
from __future__ import annotations

import re
import time
from decimal import Decimal, InvalidOperation
from html import unescape
from urllib.parse import urlencode, urljoin

from scripts.adapters.base import CatalogOffer, CatalogProduct
from scripts.adapters.web_catalog import (
    CollectionError,
    WebCatalogAdapter,
    _category,
    _specifications,
)


class WikiAdapter(WebCatalogAdapter):
    def __init__(self, **kwargs):
        # The www host redirects robots.txt to this canonical host. Starting
        # here lets us verify the policy directly rather than following a
        # redirect before checking its destination.
        super().__init__(shop_slug="wiki", base_url="https://wiki.tn", **kwargs)

    def _collect(self):
        if self._cache is not None:
            return self._cache

        endpoint = urljoin(self.base_url, "/wp-json/wc/store/v1/products")
        page_size = min(100, max(1, self.max_pages))
        products: dict[str, CatalogProduct] = {}
        offers: dict[tuple[str, str], CatalogOffer] = {}
        total_pages = 1
        page = 1

        while page <= total_pages and len(products) < self.max_pages:
            url = f"{endpoint}?{urlencode({'per_page': page_size, 'page': page})}"
            if not self._allowed(url):
                raise CollectionError(f"WooCommerce Store API is disallowed by robots.txt: {url}")
            try:
                response = self._get(url)
            except CollectionError:
                # Do not fall back to HTML or attempt another route when the
                # site's published public API is blocked.
                raise
            try:
                payload = response.json()
            except (ValueError, TypeError) as exc:
                raise CollectionError(f"Invalid WooCommerce product response from {url}") from exc
            if not isinstance(payload, list):
                raise CollectionError(f"Unexpected WooCommerce product response from {url}")

            header_pages = response.headers.get("X-WP-TotalPages")
            if header_pages and header_pages.isdigit():
                total_pages = max(1, int(header_pages))

            for item in payload:
                if not isinstance(item, dict):
                    continue
                normalized = _normalize_store_product(item)
                if normalized is None:
                    continue
                product, offer = normalized
                products.setdefault(product.source_key, product)
                if offer is not None:
                    offers[(offer.shop_slug, offer.external_id)] = offer
                if len(products) >= self.max_pages:
                    break

            if not payload:
                break
            page += 1
            if self.delay_seconds and page <= total_pages and len(products) < self.max_pages:
                time.sleep(self.delay_seconds)

        self._cache = (list(products.values()), list(offers.values()))
        return self._cache


def _normalize_store_product(item: dict):
    """Map WooCommerce Store API fields into BuyRight's shared records."""
    name = re.sub(r"\s+", " ", unescape(str(item.get("name") or ""))).strip()
    product_url = str(item.get("permalink") or "").strip()
    external_id = str(item.get("id") or item.get("sku") or "").strip()
    if not name or not product_url or not external_id:
        return None

    brands = item.get("brands") or []
    brand = None
    if brands and isinstance(brands[0], dict):
        brand = str(brands[0].get("name") or "").strip() or None

    categories = item.get("categories") or []
    source_category = categories[0].get("name") if categories and isinstance(categories[0], dict) else ""
    description = re.sub(r"<[^>]+>", " ", unescape(str(item.get("short_description") or item.get("description") or "")))
    description = re.sub(r"\s+", " ", description).strip() or None

    properties = []
    for attribute in item.get("attributes") or []:
        if isinstance(attribute, dict):
            prop_name = str(attribute.get("name") or "").strip()
            values = attribute.get("terms") or attribute.get("options") or []
            if isinstance(values, list):
                value = ", ".join(
                    str(entry.get("name") if isinstance(entry, dict) else entry).strip()
                    for entry in values
                    if entry
                )
            else:
                value = str(values).strip()
            if prop_name and value:
                properties.append({"name": prop_name, "value": value})

    source_key = re.sub(r"[^a-z0-9]+", "-", f"{brand or ''}-{name}".casefold()).strip("-")[:160]
    image = None
    images = item.get("images") or []
    if images and isinstance(images[0], dict):
        image = images[0].get("src")
    product = CatalogProduct(
        source_key=source_key or external_id,
        name=name[:200],
        brand=brand[:100] if brand else None,
        description=description,
        category=_category(source_category, name),
        specifications=_specifications(description or "", {"name": name, "additionalProperty": properties}) if properties or description else None,
        image_url=str(image) if image else None,
    )

    offer = None
    prices = item.get("prices") or {}
    raw_price = prices.get("price") if isinstance(prices, dict) else None
    currency = str(prices.get("currency_code") or "TND").upper() if isinstance(prices, dict) else "TND"
    minor_unit = prices.get("currency_minor_unit", 3) if isinstance(prices, dict) else 3
    try:
        price = Decimal(str(raw_price)).scaleb(-int(minor_unit))
        if price < 0:
            price = None
    except (InvalidOperation, TypeError, ValueError):
        price = None

    if price is not None:
        stock = item.get("stock_availability") or {}
        stock_class = str(stock.get("class") or "").casefold() if isinstance(stock, dict) else ""
        if item.get("is_in_stock") is False or "out-of-stock" in stock_class:
            availability = "unavailable"
        elif item.get("is_in_stock") is True or "in-stock" in stock_class:
            availability = "in_stock"
        else:
            availability = "unknown"
        offer = CatalogOffer(
            product_key=product.source_key,
            shop_slug="wiki",
            external_id=external_id[:160],
            price=price,
            product_url=product_url,
            availability=availability,
            currency=currency[:3],
        )
    return product, offer
