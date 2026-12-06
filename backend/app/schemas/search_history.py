"""Schemas for the search history (M6-05)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from app.models.search import SearchType
from app.verdict.types import Verdict


class SearchHistoryItem(BaseModel):
    """One line of the "Recent searches" list."""

    model_config = ConfigDict(from_attributes=True)
    id: int
    type: SearchType
    query: str | None  # None for a photo-only search
    label: str  # what the list shows
    category_id: int | None
    result_count: int  # "12 products found"
    created_at: datetime


class SearchHistoryPage(BaseModel):
    items: list[SearchHistoryItem]
    total: int
    page: int
    page_size: int


class SearchResultItem(BaseModel):
    """A product a past search found, with its verdict recomputed for today."""

    rank: int  # 1 = best match at the time of the search
    product_id: int
    name: str
    brand: str | None
    image_url: str | None
    price_at_search: Decimal | None
    # Today's best offer; None when no active shop has the product any more.
    price: Decimal | None
    currency: str | None
    shop_name: str | None
    product_url: str | None
    available: bool
    verdict: Verdict | None
    reason: str


class SearchHistoryDetail(SearchHistoryItem):
    results: list[SearchResultItem]
    has_budget: bool
