"""Similarity between free-text labels and the indexed products (Qdrant).

Used by the recommendation score: the labels are the user's wanted products and
past purchases. One chunk search per label; the best chunk of each product wins
(same idea as ``indexer.search_products``).
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

from qdrant_client import QdrantClient
from qdrant_client import models as qm

from app.core.config import settings
from app.services.embedder import Embedder
from app.services.indexer import VECTOR_NAME

logger = logging.getLogger("app.similarity")

#: Chunks fetched per label. A product missing from them counts as similarity 0.
SEARCH_LIMIT = 100


def label_similarities(
    qdrant: QdrantClient, embedder: Embedder, labels: Iterable[str]
) -> dict[str, dict[int, float]] | None:
    """``{label: {product_id: best chunk similarity}}`` for available products.

    Similarities are cosine scores clamped at 0 (a negative score means
    "unrelated", the same as not being found). Returns ``None`` after logging
    one warning if Qdrant or the embedder fails, so the caller can drop the
    semantic part instead of failing the request.
    """
    unique = list(dict.fromkeys(label.strip() for label in labels if label.strip()))
    found: dict[str, dict[int, float]] = {}
    try:
        for label in unique:
            response = qdrant.query_points(
                settings.qdrant_chunks_collection,
                query=embedder.embed_query(label),
                using=VECTOR_NAME,
                query_filter=qm.Filter(
                    must_not=[
                        qm.FieldCondition(
                            key="availability", match=qm.MatchValue(value="unavailable")
                        )
                    ]
                ),
                limit=SEARCH_LIMIT,
                with_payload=True,
            )
            best: dict[int, float] = {}
            for point in response.points:
                product_id = (point.payload or {}).get("product_id")
                if product_id is not None and point.score > best.get(product_id, 0.0):
                    best[product_id] = float(point.score)
            found[label] = best
    except Exception as exc:
        logger.warning("Similarity search failed, scoring without it: %s", exc)
        return None
    return found
