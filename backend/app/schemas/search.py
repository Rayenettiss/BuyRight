"""Schemas for keyword search (M6-04)."""

from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.products import ProductListItem, ProductSort
from app.verdict.types import Verdict


class SearchRequest(BaseModel):
    # What the user typed, price words included ("phone under 200 DT").
    q: str | None = Field(None, max_length=500)
    category_id: int | None = Field(None, gt=0)
    # Explicit bounds win over the ones parsed from q.
    min_price: Decimal | None = Field(None, ge=0)
    max_price: Decimal | None = Field(None, ge=0)
    verdict: list[Verdict] | None = None
    sort: ProductSort = ProductSort.VERDICT
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)


class ParsedQueryRead(BaseModel):
    text: str | None  # what is left to match after the price words are taken out
    price_min: Decimal | None
    price_max: Decimal | None
    understood: list[str]  # what the parser read, e.g. ["Up to 200 DT"]


class SearchPage(BaseModel):
    search_id: int
    query: str | None
    parsed: ParsedQueryRead
    items: list[ProductListItem]
    total: int
    page: int
    page_size: int
    # False → no verdicts; the frontend shows the "complete your budget" banner.
    has_budget: bool
