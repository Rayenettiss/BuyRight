"""The written explanation of a product's advice.

Gemini only puts the computed facts into words (doc 07); it never decides a
verdict, a number or a recommendation. Without a key, on any error, or when
the answer looks wrong, the fixed template is used instead.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx

from app.core.config import settings
from app.core.money import format_dt
from app.services.advice import AdviceFacts, AlternativeKind, FactCode
from app.services.indexer import chunks_of
from app.verdict.types import Verdict

logger = logging.getLogger("app.explainer")

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_CHARS = 700
OUTPUT_TOKENS = 4096
CHUNK_CHARS = 500
MAX_CHUNKS = 5
NOT_PROVIDED = "not provided"
CACHE_SECONDS = 3600
CACHE_SIZE = 500

VERDICT_TEXT = {
    Verdict.IN_BUDGET: "Fits your budget",
    Verdict.STRETCH: "A stretch",
    Verdict.OVER_BUDGET: "Over budget",
}

INSTRUCTIONS = (
    "You write the advice paragraph of a shopping app that tells a user in Tunisia "
    "whether a product fits their budget. You receive JSON facts computed by the app. "
    "Rules: write 2 to 3 short sentences in plain English, speaking to the user as 'you'. "
    "Use only the facts and numbers given; never invent a price, date, plan or feature. "
    "Write every number exactly as it appears in the facts (digits only, no thousands "
    "separators). If something is not in the facts, say it is not available. "
    "Never change the verdict. Amounts are in DT. Instalment plans are computed by the "
    "app, not offered by the shop: say 'if the shop offers it'. When an alternative is "
    "given, say why it may suit the user better using its spec differences or price. "
    "No lists, no headings, no markdown."
)


class ExplanationSource(StrEnum):
    AI = "ai"
    TEMPLATE = "template"


@dataclass(frozen=True)
class Explanation:
    text: str
    source: ExplanationSource


# ── Template ─────────────────────────────────────────────────────────


def template_explanation(advice: AdviceFacts) -> str:
    """The fixed wording: the verdict reason, the main fact, the best alternative."""
    item = advice.item
    parts = [item.result.reason]
    main = next(
        (
            f
            for f in advice.facts
            if f.code is not FactCode.INSTALMENT_PLAN or f.fits
        ),
        None,
    )
    if main is not None and main.code is not FactCode.NO_BUDGET:
        parts.append(main.text)
    for alt in advice.alternatives:
        name = alt.item.product.name
        if alt.kind is AlternativeKind.UPGRADE:
            parts.append(
                f"For {format_dt(alt.price_difference)} DT more, {name} is a close alternative."
            )
        elif alt.kind is AlternativeKind.CHEAPER_FIT:
            parts.append(
                f"{name} fits your budget today for {format_dt(-alt.price_difference)} DT less."
            )
        else:
            parts.append(f"{name} costs about the same and suits your budget better.")
        break
    return " ".join(parts)


# ── Gemini ───────────────────────────────────────────────────────────


def facts_payload(advice: AdviceFacts) -> dict[str, Any]:
    """What the model is allowed to know: computed facts and catalog text only."""
    item = advice.item
    product = item.product
    offer = item.best_offer
    return {
        "product": {
            "name": product.name,
            "brand": product.brand,
            "price_dt": format_dt(offer.price) if offer else None,
            "shop": offer.shop.name if offer else None,
            "specs": product.specifications or {},
            # The product's best chunks (doc 06 §8), not the whole page.
            "chunks": [chunk.text[:CHUNK_CHARS] for chunk in chunks_of(product)[:MAX_CHUNKS]],
        },
        "verdict": VERDICT_TEXT.get(item.result.verdict) if item.result.verdict else None,
        "verdict_reason": item.result.reason,
        "score_out_of_100": item.score,
        "facts": [
            {
                "kind": str(f.code),
                "text": f.text,
                "date": f.on.isoformat() if f.on else None,
            }
            for f in advice.facts
        ],
        "alternatives": [
            {
                "kind": str(a.kind),
                "name": a.item.product.name,
                "price_dt": format_dt(a.item.best_offer.price) if a.item.best_offer else None,
                "price_difference_dt": format_dt(a.price_difference),
                "verdict": VERDICT_TEXT.get(a.item.result.verdict)
                if a.item.result.verdict
                else None,
                "spec_differences": [
                    {
                        "spec": d.name,
                        "this_product": d.this or NOT_PROVIDED,
                        "alternative": d.other or NOT_PROVIDED,
                    }
                    for d in a.spec_diffs
                ],
            }
            for a in advice.alternatives
        ],
    }


_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _normal(number: str) -> str:
    value = number.replace(",", ".")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value.lstrip("0") or "0"


def numbers_in(text: str) -> set[str]:
    return {_normal(n) for n in _NUMBER.findall(text)}


def only_known_numbers(text: str, payload: dict[str, Any]) -> bool:
    """True when every number of the AI text appears in the facts it was given
    (plan §9: checked in code, not only in the prompt)."""
    known = numbers_in(json.dumps(payload, ensure_ascii=False, default=str))
    return numbers_in(text) <= known


class GeminiExplainer:
    """Calls Gemini's generateContent over HTTPS (no SDK dependency)."""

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
        self._cache: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = threading.Lock()

    def write(self, payload: dict[str, Any]) -> str | None:
        """The paragraph, or None when the model gave nothing usable."""
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        key = hashlib.sha256(body.encode()).hexdigest()
        with self._lock:
            cached = self._cache.get(key)
            if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1]
        response = self._client.post(
            self._url,
            headers={"x-goog-api-key": self._key, "Content-Type": "application/json"},
            json={
                "systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
                "contents": [{"role": "user", "parts": [{"text": body}]}],
                # Room for the model's thinking as well as the answer: on thinking
                # models (2.5 Pro, Flash) the thoughts count against this limit,
                # and a small one leaves an empty answer. The text length is
                # still capped by MAX_CHARS below.
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": OUTPUT_TOKENS},
            },
        )
        response.raise_for_status()
        data = response.json()
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        # Thought summaries (when a model returns them) are not the answer.
        text = " ".join(
            part.get("text", "") for part in parts if not part.get("thought")
        ).strip()
        if not text or len(text) > MAX_CHARS:
            return None
        if not only_known_numbers(text, payload):
            logger.warning("AI explanation used a number that is not in the facts: discarded")
            return None
        with self._lock:
            self._cache[key] = (time.monotonic(), text)
            while len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
        return text


_explainer: GeminiExplainer | None = None
_explainer_lock = threading.Lock()


def get_explainer() -> GeminiExplainer | None:
    """The shared Gemini client, or None when no key is set (template only)."""
    global _explainer
    if not settings.gemini_api_key:
        return None
    with _explainer_lock:
        if _explainer is None:
            _explainer = GeminiExplainer(
                settings.gemini_api_key, settings.gemini_model, settings.gemini_timeout_seconds
            )
    return _explainer


def explain(advice: AdviceFacts, explainer: GeminiExplainer | None) -> Explanation:
    """The AI paragraph when it works, the fixed template otherwise. Never raises."""
    if explainer is not None and advice.has_budget:
        try:
            text = explainer.write(facts_payload(advice))
            if text:
                return Explanation(text, ExplanationSource.AI)
        except Exception as exc:
            logger.warning("AI explanation failed, using the template: %s", exc)
    return Explanation(template_explanation(advice), ExplanationSource.TEMPLATE)
