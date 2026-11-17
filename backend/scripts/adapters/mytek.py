"""Mytek catalog adapter. Uses permitted sitemap product pages and JSON-LD."""
from scripts.adapters.web_catalog import WebCatalogAdapter


class MytekAdapter(WebCatalogAdapter):
    def __init__(self, **kwargs):
        super().__init__(shop_slug="mytek", base_url="https://www.mytek.tn", **kwargs)
