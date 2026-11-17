"""Electro Tounes catalog adapter for permitted public product pages."""
from scripts.adapters.web_catalog import WebCatalogAdapter


class ElectroTounesAdapter(WebCatalogAdapter):
    def __init__(self, **kwargs):
        super().__init__(
            shop_slug="electro-tounes",
            base_url="https://et.com.tn",
            **kwargs,
        )
