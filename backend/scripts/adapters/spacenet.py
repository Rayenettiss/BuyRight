"""SpaceNet catalog adapter for robots.txt-permitted public product pages."""
from scripts.adapters.web_catalog import WebCatalogAdapter


class SpaceNetAdapter(WebCatalogAdapter):
    #: PrestaShop search page (checked against robots.txt before it is read).
    search_path = "/recherche?controller=search&s={query}"

    def __init__(self, **kwargs):
        # robots.txt publishes a ten second delay in the site's crawler group.
        kwargs.setdefault("delay_seconds", 10.0)
        super().__init__(shop_slug="spacenet", base_url="https://spacenet.tn", **kwargs)
