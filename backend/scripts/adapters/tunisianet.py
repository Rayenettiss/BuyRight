"""Tunisianet catalog adapter. Uses permitted sitemap product pages and JSON-LD."""
from scripts.adapters.web_catalog import WebCatalogAdapter


class TunisianetAdapter(WebCatalogAdapter):
    #: PrestaShop search page (checked against robots.txt before it is read).
    search_path = "/recherche?controller=search&s={query}"

    def __init__(self, **kwargs):
        super().__init__(shop_slug="tunisianet", base_url="https://www.tunisianet.com.tn", **kwargs)
