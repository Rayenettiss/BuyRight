"""Free-text constraints of a search (M7-08).

"a laptop for school under 1500, 16GB RAM, not Lenovo" becomes structured
constraints: product words, a category, price bounds, brands to keep or avoid
and spec words ("16GB RAM"). Gemini only structures what the user wrote; the
filtering and the verdicts stay rule-based (doc 07). Every value the model
returns is checked in code against the text, and any failure (no key, timeout,
bad JSON, an unknown field) falls back to the price parser. Nothing here raises.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from decimal import Decimal
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import settings
from app.core.money import format_dt
from app.schemas.search import ConstraintChip, ConstraintSource
from app.services.explainer import GEMINI_URL, _normal, numbers_in
from app.services.query_parser import parse_query
from app.services.search import fold, tokens_of

logger = logging.getLogger("app.constraints")

CACHE_SECONDS = 3600
CACHE_SIZE = 300

INSTRUCTIONS = (
    "Extract shopping constraints from the user's request. Copy words from the request; "
    "never add a brand, spec, price or category that is not stated. Prices are in DT. "
    "Output JSON only."
)

_STRINGS = {"type": "ARRAY", "items": {"type": "STRING"}}


def response_schema(categories: list[str]) -> dict[str, Any]:
    category: dict[str, Any] = {"type": "STRING", "nullable": True}
    if categories:
        category["enum"] = list(categories)
    return {
        "type": "OBJECT",
        "properties": {
            "text": {"type": "STRING", "nullable": True},
            "category": category,
            "min_price": {"type": "NUMBER", "nullable": True},
            "max_price": {"type": "NUMBER", "nullable": True},
            "include_brands": _STRINGS,
            "exclude_brands": _STRINGS,
            "must_have": _STRINGS,
        },
    }


class SearchConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(None, max_length=200)  # product words only
    category: str | None = Field(None, max_length=80)  # must be a catalog category name
    min_price: Decimal | None = Field(None, ge=0, le=1_000_000)
    max_price: Decimal | None = Field(None, ge=0, le=1_000_000)
    include_brands: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=5
    )
    exclude_brands: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=5
    )
    must_have: list[Annotated[str, Field(max_length=40)]] = Field(
        default_factory=list, max_length=6
    )


def parser_constraints(text: str) -> SearchConstraints:
    """The deterministic reading: the price parser only, never a brand or a spec."""
    parsed = parse_query(text)
    return SearchConstraints(
        text=parsed.text[:200] if parsed.text else None,
        min_price=parsed.price_min,
        max_price=parsed.price_max,
    )


# ── Gemini ───────────────────────────────────────────────────────────


class GeminiConstraintReader:
    """Calls Gemini's generateContent over HTTPS (same client style as the explainer)."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(timeout=timeout, transport=transport)
        self._url = GEMINI_URL.format(model=model)
        self._key = api_key
        self._cache: OrderedDict[str, tuple[float, SearchConstraints]] = OrderedDict()
        self._lock = threading.Lock()

    def read(self, text: str, categories: list[str]) -> SearchConstraints | None:
        """The constraints the model found, or None when it gave nothing usable.
        Raises on HTTP or JSON errors; ``understand`` catches them."""
        raw = json.dumps({"request": text, "categories": sorted(categories)}, sort_keys=True)
        key = hashlib.sha256(raw.encode()).hexdigest()
        with self._lock:
            cached = self._cache.get(key)
            if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1]
        prompt = f"Request: {text}\nCategories: {', '.join(categories) or 'none'}"
        response = self._client.post(
            self._url,
            headers={"x-goog-api-key": self._key, "Content-Type": "application/json"},
            json={
                "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0,
                    "maxOutputTokens": 300,
                    "responseMimeType": "application/json",
                    "responseSchema": response_schema(categories),
                },
            },
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        body = " ".join(part.get("text", "") for part in parts).strip()
        if not body:
            return None
        found = SearchConstraints.model_validate(json.loads(body))
        with self._lock:
            self._cache[key] = (time.monotonic(), found)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return found


_reader: GeminiConstraintReader | None = None
_reader_lock = threading.Lock()


def get_constraint_reader() -> GeminiConstraintReader | None:
    """The shared Gemini client, or None when no key is set (parser only)."""
    global _reader
    if not settings.gemini_api_key:
        return None
    with _reader_lock:
        if _reader is None:
            _reader = GeminiConstraintReader(
                settings.gemini_api_key, settings.gemini_model, settings.gemini_timeout_seconds
            )
    return _reader


# ── Guards (in code, not only in the prompt) ─────────────────────────


def _price_ok(value: Decimal | None, parser_value: Decimal | None, known: set[str]) -> bool:
    if value is None:
        return False
    if parser_value is not None and value == parser_value:
        return True
    return _normal(format(value.normalize(), "f")) in known


def _words_in(values: list[str], folded_text: str) -> list[str]:
    kept: list[str] = []
    for value in values:
        cleaned = " ".join(value.split())
        if cleaned and fold(cleaned) in folded_text and cleaned not in kept:
            kept.append(cleaned)
    return kept


def validate_ai(
    found: SearchConstraints, text: str, categories: list[str]
) -> SearchConstraints:
    """Keeps only what the user's text supports; the parser's values replace the rest."""
    parser = parser_constraints(text)
    folded = fold(text)
    known = numbers_in(text)

    low = found.min_price if _price_ok(found.min_price, parser.min_price, known) else None
    high = found.max_price if _price_ok(found.max_price, parser.max_price, known) else None
    if low is None:
        low = parser.min_price
    if high is None:
        high = parser.max_price
    if low is not None and high is not None and low > high:
        low, high = parser.min_price, parser.max_price

    by_name = {c.casefold(): c for c in categories}
    category = by_name.get((found.category or "").strip().casefold())

    words = set(tokens_of(text))
    product_text = " ".join((found.text or "").split()) or None
    if product_text is not None and not set(tokens_of(product_text)) <= words:
        product_text = None
    if product_text is None and category is None:
        product_text = parser.text

    return SearchConstraints(
        text=product_text,
        category=category,
        min_price=low,
        max_price=high,
        include_brands=_words_in(found.include_brands, folded),
        exclude_brands=_words_in(found.exclude_brands, folded),
        must_have=_words_in(found.must_have, folded),
    )


def understand(
    text: str, reader: GeminiConstraintReader | None, categories: list[str]
) -> tuple[SearchConstraints, ConstraintSource]:
    """The AI reading when it works and checks out, the price parser otherwise."""
    if reader is not None:
        try:
            found = reader.read(text, categories)
            if found is not None:
                return validate_ai(found, text, categories), ConstraintSource.AI
        except Exception as exc:  # timeout, HTTP error, bad JSON, unknown field...
            logger.warning("AI constraints failed, using the parser: %s", exc)
    return parser_constraints(text), ConstraintSource.PARSER


def chips_of(c: SearchConstraints, category_label: str | None) -> list[ConstraintChip]:
    """What the user sees and can edit, in English."""
    chips: list[ConstraintChip] = []
    if category_label:
        chips.append(ConstraintChip(kind="category", label=category_label, value=category_label))
    if c.min_price is not None:
        value = format_dt(c.min_price)
        chips.append(ConstraintChip(kind="min_price", label=f"From {value} DT", value=value))
    if c.max_price is not None:
        value = format_dt(c.max_price)
        chips.append(ConstraintChip(kind="max_price", label=f"Up to {value} DT", value=value))
    chips += [
        ConstraintChip(kind="include_brand", label=f"Brand: {b}", value=b)
        for b in c.include_brands
    ]
    chips += [
        ConstraintChip(kind="exclude_brand", label=f"Not {b}", value=b) for b in c.exclude_brands
    ]
    chips += [ConstraintChip(kind="must_have", label=m, value=m) for m in c.must_have]
    return chips
