"""Schemas for keyword search (M6-04) and the live search (search form)."""

from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from app.models.jobs import JobStatus
from app.schemas.products import ProductListItem, ProductSort
from app.verdict.types import Verdict


class MatchMode(StrEnum):
    EXACT = "exact"  # every word must appear (keywords only, no semantic hits)
    SIMILAR = "similar"  # keywords + products close in meaning above min_similarity


class SearchMode(StrEnum):
    EXISTING = "existing"  # the products already saved, no scraping
    NEW = "new"  # read the chosen shops now for this query, then rank what was read


class MaxPriceSource(StrEnum):
    USER = "user"  # max_price in the request, or "under 200 DT" in the text
    SPENDABLE_NOW = "spendable_now"  # what one purchase can cost now (financial summary)
    NONE = "none"  # no cap


class SearchRequest(BaseModel):
    # What the user typed, price words included ("phone under 200 DT").
    q: str | None = Field(None, max_length=500)
    category_id: int | None = Field(None, gt=0)
    # Explicit bounds win over the ones parsed from q.
    min_price: Decimal | None = Field(None, ge=0)
    max_price: Decimal | None = Field(None, ge=0)
    verdict: list[Verdict] | None = None
    # Default: verdict order; relevance (closeness to the query) in mode "new".
    sort: ProductSort | None = None
    page: int = Field(1, ge=1)
    page_size: int = Field(20, ge=1, le=100)
    # Shops to search; omitted = the user's shops. Any active shop can be chosen.
    shop_ids: list[int] | None = Field(None, max_length=20)
    match: MatchMode = MatchMode.SIMILAR
    min_similarity: float | None = Field(None, ge=0.3, le=0.95)  # omitted = 0.5
    # Omitted = "existing" (old callers). Sending a mode (the search form) also caps
    # the price at what the user can spend now when max_price is missing.
    mode: SearchMode | None = None
    # Old flag: live=true means mode "new". Ignored when mode is sent.
    live: bool | None = None
    # Understood constraints (POST /search/understand), applied by rules before the text.
    include_brands: list[str] | None = Field(None, max_length=5)
    exclude_brands: list[str] | None = Field(None, max_length=5)
    must_have: list[str] | None = Field(None, max_length=6)
    # History label: the sentence the user typed (the query holds the product words).
    label: str | None = Field(None, max_length=200)


class ConstraintSource(StrEnum):
    AI = "ai"
    PARSER = "parser"


class UnderstandRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class ConstraintChip(BaseModel):
    kind: Literal[
        "category", "max_price", "min_price", "include_brand", "exclude_brand", "must_have"
    ]
    label: str  # "Laptops", "Up to 1500 DT", "From 300 DT", "Brand: Dell", "Not Lenovo", "16GB RAM"
    value: str


class UnderstandRead(BaseModel):
    text: str | None  # the product words left to search
    category_id: int | None
    min_price: Decimal | None
    max_price: Decimal | None
    include_brands: list[str]
    exclude_brands: list[str]
    must_have: list[str]
    source: ConstraintSource
    chips: list[ConstraintChip]


class ParsedQueryRead(BaseModel):
    text: str | None  # what is left to match after the price words are taken out
    price_min: Decimal | None
    price_max: Decimal | None
    understood: list[str]  # what the parser read, e.g. ["Up to 200 DT"]


class SearchFiltersRead(BaseModel):
    shop_ids: list[int]
    match: MatchMode
    min_similarity: float
    mode: SearchMode
    max_price_used: Decimal | None  # the cap really applied
    max_price_source: MaxPriceSource
    # The other constraints applied (to run the same search again with another amount).
    category_id: int | None = None
    min_price: Decimal | None = None
    include_brands: list[str] = []
    exclude_brands: list[str] = []
    must_have: list[str] = []


class LiveScanStatus(StrEnum):
    STARTED = "started"  # POST: a search job was created now
    RUNNING = "running"  # GET: the search's job still runs
    FINISHED = "finished"  # GET: the search's job ended (see job_status)
    BUSY = "busy"  # another live search of the user runs (job_id of that job)
    UNAVAILABLE = "unavailable"  # no chosen shop can be read live, or no words to search
    OFF = "off"  # mode "existing", or live reading is switched off on the server


class LiveScanRead(BaseModel):
    status: LiveScanStatus
    job_id: int | None = None  # follow it: GET /jobs/{id} or WebSocket /jobs/{id}/ws
    job_status: JobStatus | None = None
    shop_ids: list[int] = []  # shops being read
    skipped_shop_ids: list[int] = []  # chosen shops left out (no live reader, or over the limit)
    reason: str | None = None  # short English sentence for the UI


class SearchExplainRead(BaseModel):
    """Why the list is short or not what was asked. Computed by rules, no AI."""

    # Fresh products considered (mode "new"); null in other modes.
    read_count: int | None = None
    # Query words (3+ letters, not generic) that no result holds in its name, brand,
    # category or specifications.
    missing_words: list[str] = []
    # Products that match the text but cost more than the price cap. With missing
    # words, only the ones holding all of them.
    above_cap_count: int = 0
    above_cap_min_price: Decimal | None = None
    above_cap_max_price: Decimal | None = None
    # Where the fresh products read went (mode "new", else null/0): each product is
    # counted once, in the first reason that drops it. other_category_count +
    # excluded_by_filters_count + above_cap_count + not_close_enough_count +
    # hidden_by_verdict_count + shown_count = read_count.
    other_category_count: int | None = None
    excluded_by_filters_count: int = 0
    above_cap_total: int = 0
    not_close_enough_count: int = 0
    hidden_by_verdict_count: int = 0
    shown_count: int | None = None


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
    filters: SearchFiltersRead
    live: LiveScanRead | None = None
    explain: SearchExplainRead = SearchExplainRead()
