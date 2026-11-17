"""Shared adapter contract. Shop integrations must normalize to these records."""
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass(frozen=True)
class CatalogProduct:
    source_key: str
    name: str
    brand: str | None
    description: str | None
    category: str
    specifications: dict | None
    image_url: str | None = None


@dataclass(frozen=True)
class CatalogOffer:
    product_key: str
    shop_slug: str
    external_id: str
    price: Decimal
    product_url: str
    availability: str = "unknown"
    currency: str = "TND"


class CatalogAdapter(Protocol):
    def products(self) -> list[CatalogProduct]: ...

    def offers(self) -> list[CatalogOffer]: ...
