"""Optional vector search dependencies for the personal product list.

The score of a product uses vector similarities (Qdrant + a local embedding
model) when they are available, and degrades gracefully when they are not:
the list endpoints never fail because of them. Both are FastAPI dependencies so
tests can override them.

``fastembed`` is optional (``requirements-ml.txt``, not installed in CI) and is
only imported lazily by ``FastEmbedEmbedder``, never at import time here.
"""

import logging
from functools import cache

from qdrant_client import QdrantClient

from app.core.config import settings
from app.core.qdrant import get_qdrant
from app.services.embedder import Embedder, FastEmbedEmbedder

logger = logging.getLogger("app.embedding")


@cache
def get_embedder() -> Embedder | None:
    """The local embedding model, or ``None`` when it cannot be loaded.

    Built once per process (loading the model is slow). Logs once on failure;
    the result, ``None`` included, is kept until the process restarts.
    """
    try:
        return FastEmbedEmbedder(settings.embedding_model)
    except Exception as exc:  # fastembed not installed, or the model won't load
        logger.warning(
            "Embedding model unavailable (%s): scores are computed without "
            "semantic similarity. Install requirements-ml.txt to enable it.",
            exc,
        )
        return None


@cache
def get_optional_qdrant() -> QdrantClient | None:
    """The Qdrant client. Connection errors surface at query time and are
    handled in ``app.services.similarity``."""
    return get_qdrant()
