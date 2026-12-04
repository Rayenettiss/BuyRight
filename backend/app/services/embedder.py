"""Text embedders: a small interface, the real fastembed one and a fake for tests.

The real model needs ``pip install -r requirements-ml.txt``. ``fastembed`` is
imported lazily, inside ``FastEmbedEmbedder.__init__``, so the API and CI never
import it.
"""

import hashlib
import math
from typing import Protocol, runtime_checkable

#: Multilingual (~50 languages, French and Arabic included), 768 dimensions, no prefixes.
DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2"
_E5_SMALL = "intfloat/multilingual-e5-small"
_E5_SMALL_DIM = 384


@runtime_checkable
class Embedder(Protocol):
    model_name: str
    dim: int

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedEmbedder:
    """Local ONNX embeddings through fastembed (no API key, no GPU needed)."""

    def __init__(self, model_name: str = DEFAULT_MODEL) -> None:
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:
            raise RuntimeError(
                "fastembed is not installed. Run: pip install -r requirements-ml.txt"
            ) from exc

        self.model_name = model_name
        # e5 models were trained with these prefixes; other models want none.
        is_e5 = "e5" in model_name.casefold()
        self._passage_prefix = "passage: " if is_e5 else ""
        self._query_prefix = "query: " if is_e5 else ""

        supported = {m["model"] for m in TextEmbedding.list_supported_models()}
        if model_name == _E5_SMALL and model_name not in supported:
            from fastembed.common.model_description import ModelSource, PoolingType

            TextEmbedding.add_custom_model(
                model=model_name,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=model_name),
                dim=_E5_SMALL_DIM,
                model_file="onnx/model.onnx",
            )
        self._model = TextEmbedding(model_name=model_name)
        self.dim = len(next(iter(self._model.embed(["dimension probe"]))))

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prefixed = [self._passage_prefix + t for t in texts]
        return [[float(x) for x in v] for v in self._model.embed(prefixed)]

    def embed_query(self, text: str) -> list[float]:
        vector = next(iter(self._model.embed([self._query_prefix + text])))
        return [float(x) for x in vector]


class FakeEmbedder:
    """Deterministic embedder for tests: the vector is derived from a text hash.

    The same text always gives the same unit vector, so a query identical to a
    chunk text finds that chunk first. ``calls`` counts embed requests and
    ``passages_embedded`` the texts embedded, to assert "nothing was embedded".
    """

    def __init__(self, model_name: str = "fake-embedder", dim: int = 16) -> None:
        self.model_name = model_name
        self.dim = dim
        self.calls = 0
        self.passages_embedded = 0

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(f"{self.model_name}|{text}".encode()).digest()
        raw = [digest[i % len(digest)] - 127.5 for i in range(self.dim)]
        norm = math.sqrt(sum(x * x for x in raw)) or 1.0
        return [x / norm for x in raw]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        self.passages_embedded += len(texts)
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)
