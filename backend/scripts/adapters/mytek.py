"""Mytek stub. No live collection or scraping is implemented."""
from scripts.adapters.base import CatalogOffer, CatalogProduct


class MytekAdapter:
    """Empty until an approved feed/API or compliant collection is integrated."""

    def products(self) -> list[CatalogProduct]:
        return []

    def offers(self) -> list[CatalogOffer]:
        return []
