from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class ShopRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    slug: str
    base_url: str
    domain: str
    is_active: bool


class OfferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    shop_id: int
    external_id: str
    price: Decimal
    currency: str
    product_url: str
    availability: str
    last_checked_at: datetime | None
    shop: ShopRead


class ProductRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    catalog_key: str
    name: str
    brand: str | None
    description: str | None
    category_id: int
    specifications: dict | None
    image_url: str | None
    offers: list[OfferRead]


class ProductPage(BaseModel):
    items: list[ProductRead]
    total: int
    page: int
    page_size: int

class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
