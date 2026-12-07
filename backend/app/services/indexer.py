"""Index the product catalog in Qdrant (chunks + vectors), only where it changed.

Two collections, both with one named vector ``"text"`` (cosine):

* ``products``: one point per product (id = Postgres product id), holding the
  vector of its identity chunk.
* ``product_chunks``: one point per chunk (id = uuid5 of ``"{product_id}:{chunk_idx}"``).

Postgres (``product_chunks`` table) remembers each chunk's hash, the model that
embedded it and when. A chunk is embedded only if it is new, its text changed,
the model changed, a previous run failed before storing it, or its point is
missing in Qdrant. Price and stock changes only rewrite payloads (no embedding).

This module builds no search endpoint: ``search_products`` is a debug helper
for the CLI (``python -m scripts.index_catalog --query ...``).
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client import models as qm
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.models.catalog import Product, ProductChunk
from app.models.enums import ChunkType
from app.services.chunking import Chunk, build_chunks
from app.services.embedder import Embedder

logger = logging.getLogger("app.indexer")

VECTOR_NAME = "text"
POINT_NAMESPACE = uuid.UUID("6f1c2b0e-8a53-4c0d-9e47-3b5a1d7c9e21")  # never change it
AVAILABILITY_ORDER = {"in_stock": 0, "unknown": 1, "unavailable": 2}
SEARCH_CANDIDATES = 50

_PRODUCT_INDEXES = {
    "price": qm.PayloadSchemaType.FLOAT,
    "category_id": qm.PayloadSchemaType.INTEGER,
    "availability": qm.PayloadSchemaType.KEYWORD,
    "shop_ids": qm.PayloadSchemaType.INTEGER,
}
_CHUNK_INDEXES = {
    **_PRODUCT_INDEXES,
    "product_id": qm.PayloadSchemaType.INTEGER,
    "chunk_type": qm.PayloadSchemaType.KEYWORD,
}


class IndexerError(RuntimeError):
    """A problem the user must fix (for example a vector size mismatch)."""


@dataclass
class IndexResult:
    """What a run did (with ``dry_run``: what it would do)."""

    products_seen: int = 0
    chunks_embedded: int = 0
    chunks_unchanged: int = 0
    chunks_deleted: int = 0
    payloads_updated: int = 0
    embedding_calls: int = 0
    products_deleted: int = 0
    failures: int = 0
    dry_run: bool = False


def chunk_point_id(product_id: int, chunk_idx: int) -> str:
    return str(uuid.uuid5(POINT_NAMESPACE, f"{product_id}:{chunk_idx}"))


# --- payloads ---------------------------------------------------------------


def product_payload(product: Product) -> dict[str, Any]:
    """Filterable facts of a product, copied on its point and on every chunk point.

    availability is the best state among the offers (in_stock > unknown >
    unavailable); a product without offers is "unavailable": stock is never
    invented. price is the lowest price among offers that are not unavailable.
    """
    states = [
        o.availability if o.availability in AVAILABILITY_ORDER else "unknown"
        for o in product.offers
    ]
    availability = min(states, key=AVAILABILITY_ORDER.__getitem__, default="unavailable")
    prices = [o.price for o in product.offers if o.availability != "unavailable"]
    return {
        "category_id": product.category_id,
        "category": product.category.name if product.category else None,
        "brand": product.brand,
        "price": float(min(prices)) if prices else None,
        "availability": availability,
        "shop_ids": sorted({o.shop_id for o in product.offers}),
    }


def chunks_of(product: Product) -> list[Chunk]:
    return build_chunks(
        name=product.name,
        brand=product.brand,
        category=product.category.name if product.category else None,
        description=product.description,
        specifications=product.specifications,
    )


# --- Qdrant collections -------------------------------------------------------


def _vector_size(qdrant: QdrantClient, name: str) -> int | None:
    vectors = qdrant.get_collection(name).config.params.vectors
    params = vectors.get(VECTOR_NAME) if isinstance(vectors, dict) else vectors
    return params.size if params is not None else None


def _ensure_collection(
    qdrant: QdrantClient,
    name: str,
    dim: int,
    indexes: dict[str, qm.PayloadSchemaType],
    *,
    recreate: bool,
) -> None:
    if recreate and qdrant.collection_exists(name):
        qdrant.delete_collection(name)
    if qdrant.collection_exists(name):
        size = _vector_size(qdrant, name)
        if size != dim:
            raise IndexerError(
                f"Qdrant collection '{name}' has vectors of size {size} but the "
                f"embedding model gives size {dim}. Rerun with --recreate to "
                "rebuild the collections."
            )
        return
    qdrant.create_collection(
        collection_name=name,
        vectors_config={
            VECTOR_NAME: qm.VectorParams(size=dim, distance=qm.Distance.COSINE)
        },
    )
    for field_name, schema in indexes.items():
        qdrant.create_payload_index(name, field_name=field_name, field_schema=schema)


def _scroll_payloads(qdrant: QdrantClient, name: str) -> dict[Any, dict[str, Any]]:
    """Every point id of a collection with its payload (empty if it is missing)."""
    found: dict[Any, dict[str, Any]] = {}
    if not qdrant.collection_exists(name):
        return found
    offset = None
    while True:
        points, offset = qdrant.scroll(
            name, limit=256, offset=offset, with_payload=True, with_vectors=False
        )
        for point in points:
            found[point.id] = dict(point.payload or {})
        if offset is None:
            return found


# --- the indexer ----------------------------------------------------------------


@dataclass
class _Job:
    product: Product
    payload: dict[str, Any]
    chunk: Chunk
    row: ProductChunk | None


@dataclass
class _Plan:
    """What indexing a set of products needs (nothing is written yet)."""

    jobs: list[_Job] = field(default_factory=list)
    unchanged: list[tuple[Product, dict[str, Any], Chunk]] = field(default_factory=list)
    expected_chunk_ids: set[str] = field(default_factory=set)
    stale_chunk_ids: set[str] = field(default_factory=set)
    stale_rows: list[ProductChunk] = field(default_factory=list)


def _plan_products(
    products: list[Product],
    rows_by_product: dict[int, dict[int, ProductChunk]],
    known_products: dict[Any, dict[str, Any]],
    known_chunks: dict[Any, dict[str, Any]],
    embedder: Embedder,
    *,
    recreate: bool,
) -> _Plan:
    """Which chunks of these products must be embedded, kept, or dropped."""
    plan = _Plan()
    for product in products:
        payload = product_payload(product)
        chunks = chunks_of(product)
        rows = rows_by_product.get(product.id, {})
        keep = {c.chunk_idx for c in chunks}
        for idx, row in rows.items():
            if idx not in keep:
                plan.stale_rows.append(row)
                plan.stale_chunk_ids.add(chunk_point_id(product.id, idx))
        product_point_missing = product.id not in known_products
        for chunk in chunks:
            point_id = chunk_point_id(product.id, chunk.chunk_idx)
            plan.expected_chunk_ids.add(point_id)
            row = rows.get(chunk.chunk_idx)
            needs_embedding = (
                recreate
                or row is None
                or row.content_hash != chunk.content_hash
                or row.embedding_model != embedder.model_name
                or row.embedded_at is None
                or point_id not in known_chunks
                or (chunk.chunk_type is ChunkType.IDENTITY and product_point_missing)
            )
            if needs_embedding:
                plan.jobs.append(_Job(product, payload, chunk, row))
            else:
                plan.unchanged.append((product, payload, chunk))
    return plan


def _payload_updates(
    products: list[Product],
    plan: _Plan,
    known_products: dict[Any, dict[str, Any]],
    known_chunks: dict[Any, dict[str, Any]],
) -> list[tuple[str, Any, dict[str, Any]]]:
    """Payload-only updates (price, stock, category...): no embedding at all."""
    products_name = settings.qdrant_products_collection
    chunks_name = settings.qdrant_chunks_collection
    updates: list[tuple[str, Any, dict[str, Any]]] = []
    identity_embedded = {
        j.product.id for j in plan.jobs if j.chunk.chunk_type is ChunkType.IDENTITY
    }
    for product in products:
        if product.id not in identity_embedded and product.id in known_products:
            payload = product_payload(product)
            if known_products[product.id] != payload:
                updates.append((products_name, product.id, payload))
    for product, payload, chunk in plan.unchanged:
        point_id = chunk_point_id(product.id, chunk.chunk_idx)
        wanted = _chunk_payload(payload, product.id, chunk)
        if known_chunks.get(point_id) != wanted:
            updates.append((chunks_name, point_id, wanted))
    return updates


def _write_plan(
    session: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    plan: _Plan,
    payload_updates: list[tuple[str, Any, dict[str, Any]]],
    deleted_chunk_ids: set[str],
    orphan_product_ids: list[Any],
    result: IndexResult,
) -> None:
    """Postgres rows, vectors, payloads and deletions of a plan (not a dry run)."""
    products_name = settings.qdrant_products_collection
    chunks_name = settings.qdrant_chunks_collection
    jobs = plan.jobs
    batch_size = max(1, settings.embedding_batch_size)
    batches = [jobs[i : i + batch_size] for i in range(0, len(jobs), batch_size)]

    # Postgres first: rows get their new text/hash and stay "not embedded" until
    # Qdrant has the vector.
    for job in jobs:
        _save_row(session, job)
    for row in plan.stale_rows:
        session.delete(row)
    session.flush()

    # Embedding, batched across products. A Qdrant failure leaves the chunks of
    # that batch with embedded_at = NULL, so the next run retries them.
    for batch in batches:
        vectors = embedder.embed_passages([j.chunk.text for j in batch])
        result.embedding_calls += 1
        try:
            _store_batch(qdrant, batch, vectors, products_name, chunks_name)
        except Exception:
            logger.warning(
                "Qdrant write failed for %d chunks; they will be retried on the next run",
                len(batch),
                exc_info=True,
            )
            result.failures += len(batch)
            continue
        now = datetime.now(UTC)
        for job in batch:
            assert job.row is not None
            job.row.embedding_model = embedder.model_name
            job.row.embedded_at = now
        result.chunks_embedded += len(batch)
    session.flush()

    for name, point_id, payload in payload_updates:
        try:
            qdrant.overwrite_payload(name, payload=payload, points=[point_id], wait=True)
        except Exception:
            logger.warning("Qdrant payload update failed for point %s", point_id, exc_info=True)
            result.failures += 1
            result.payloads_updated -= 1

    _delete_points(qdrant, chunks_name, sorted(deleted_chunk_ids), result)
    _delete_points(qdrant, products_name, orphan_product_ids, result)


def index_catalog(
    session: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    *,
    dry_run: bool = False,
    recreate: bool = False,
) -> IndexResult:
    """Bring Qdrant in line with the catalog, embedding only what changed.

    The session is flushed but never committed: the caller owns the transaction.
    With ``dry_run`` nothing is written (Postgres, Qdrant) and nothing is
    embedded; the result counts what a real run would do (``embedding_calls`` is
    the number of batches it would send to the model).
    """
    products_name = settings.qdrant_products_collection
    chunks_name = settings.qdrant_chunks_collection
    result = IndexResult(dry_run=dry_run)

    if not dry_run:
        _ensure_collection(
            qdrant, products_name, embedder.dim, _PRODUCT_INDEXES, recreate=recreate
        )
        _ensure_collection(
            qdrant, chunks_name, embedder.dim, _CHUNK_INDEXES, recreate=recreate
        )
    # What Qdrant holds now (a dry run or a recreate starts from nothing it can trust)
    if recreate:
        known_products: dict[Any, dict[str, Any]] = {}
        known_chunks: dict[Any, dict[str, Any]] = {}
    else:
        known_products = _scroll_payloads(qdrant, products_name)
        known_chunks = _scroll_payloads(qdrant, chunks_name)

    products = list(
        session.scalars(
            select(Product)
            .options(selectinload(Product.category), selectinload(Product.offers))
            .order_by(Product.id)
        ).all()
    )
    result.products_seen = len(products)
    rows_by_product: dict[int, dict[int, ProductChunk]] = {}
    for row in session.scalars(select(ProductChunk)):
        rows_by_product.setdefault(row.product_id, {})[row.chunk_idx] = row

    plan = _plan_products(
        products, rows_by_product, known_products, known_chunks, embedder, recreate=recreate
    )

    orphan_chunk_ids = {pid for pid in known_chunks if pid not in plan.expected_chunk_ids}
    deleted_chunk_ids = plan.stale_chunk_ids | orphan_chunk_ids
    live_product_ids = {p.id for p in products}
    orphan_product_ids = [pid for pid in known_products if pid not in live_product_ids]

    result.chunks_unchanged = len(plan.unchanged)
    result.chunks_deleted = len(deleted_chunk_ids)
    result.products_deleted = len(orphan_product_ids)
    payload_updates = _payload_updates(products, plan, known_products, known_chunks)
    result.payloads_updated = len(payload_updates)

    if dry_run:
        batch_size = max(1, settings.embedding_batch_size)
        result.chunks_embedded = len(plan.jobs)
        result.embedding_calls = -(-len(plan.jobs) // batch_size)
        return result

    _write_plan(
        session, qdrant, embedder, plan, payload_updates, deleted_chunk_ids,
        orphan_product_ids, result,
    )
    return result


def _retrieve_payloads(
    qdrant: QdrantClient, name: str, ids: list[Any]
) -> dict[Any, dict[str, Any]]:
    """Payloads of the given points that exist (missing ids are left out)."""
    found: dict[Any, dict[str, Any]] = {}
    for i in range(0, len(ids), 256):
        for point in qdrant.retrieve(
            name, ids=ids[i : i + 256], with_payload=True, with_vectors=False
        ):
            found[point.id] = dict(point.payload or {})
    return found


def index_products(
    session: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    product_ids: list[int],
) -> IndexResult:
    """Index only these products (a live scan saves a few at a time).

    Same rules as ``index_catalog`` for each product: only new or changed chunks
    (or a changed model, or a missing point) are embedded, payloads are
    refreshed, stale chunks are deleted. Nothing else is touched: no orphan
    deletion, no recreate. Collections are created when missing. The session is
    flushed but never committed.
    """
    products_name = settings.qdrant_products_collection
    chunks_name = settings.qdrant_chunks_collection
    result = IndexResult()
    ids = sorted(set(product_ids))
    _ensure_collection(qdrant, products_name, embedder.dim, _PRODUCT_INDEXES, recreate=False)
    _ensure_collection(qdrant, chunks_name, embedder.dim, _CHUNK_INDEXES, recreate=False)
    if not ids:
        return result

    products = list(
        session.scalars(
            select(Product)
            .where(Product.id.in_(ids))
            .options(selectinload(Product.category), selectinload(Product.offers))
            .order_by(Product.id)
        ).all()
    )
    result.products_seen = len(products)
    rows_by_product: dict[int, dict[int, ProductChunk]] = {}
    for row in session.scalars(select(ProductChunk).where(ProductChunk.product_id.in_(ids))):
        rows_by_product.setdefault(row.product_id, {})[row.chunk_idx] = row

    chunk_point_ids = {
        chunk_point_id(p.id, c.chunk_idx) for p in products for c in chunks_of(p)
    } | {
        chunk_point_id(pid, idx) for pid, rows in rows_by_product.items() for idx in rows
    }
    known_products = _retrieve_payloads(qdrant, products_name, [p.id for p in products])
    known_chunks = _retrieve_payloads(qdrant, chunks_name, sorted(chunk_point_ids))

    plan = _plan_products(
        products, rows_by_product, known_products, known_chunks, embedder, recreate=False
    )
    result.chunks_unchanged = len(plan.unchanged)
    result.chunks_deleted = len(plan.stale_chunk_ids)
    payload_updates = _payload_updates(products, plan, known_products, known_chunks)
    result.payloads_updated = len(payload_updates)
    _write_plan(session, qdrant, embedder, plan, payload_updates, plan.stale_chunk_ids, [], result)
    return result


def _chunk_payload(payload: dict[str, Any], product_id: int, chunk: Chunk) -> dict[str, Any]:
    return {
        **payload,
        "product_id": product_id,
        "chunk_type": str(chunk.chunk_type),
        "chunk_idx": chunk.chunk_idx,
    }


def _save_row(session: Session, job: _Job) -> None:
    chunk = job.chunk
    if job.row is None:
        job.row = ProductChunk(product_id=job.product.id, chunk_idx=chunk.chunk_idx)
        session.add(job.row)
    job.row.chunk_type = str(chunk.chunk_type)
    job.row.text = chunk.text
    job.row.content_hash = chunk.content_hash
    job.row.embedded_at = None


def _store_batch(
    qdrant: QdrantClient,
    batch: list[_Job],
    vectors: list[list[float]],
    products_name: str,
    chunks_name: str,
) -> None:
    chunk_points: list[qm.PointStruct] = []
    product_points: list[qm.PointStruct] = []
    for job, vector in zip(batch, vectors, strict=True):
        product_id = job.product.id
        chunk_points.append(
            qm.PointStruct(
                id=chunk_point_id(product_id, job.chunk.chunk_idx),
                vector={VECTOR_NAME: vector},
                payload=_chunk_payload(job.payload, product_id, job.chunk),
            )
        )
        if job.chunk.chunk_type is ChunkType.IDENTITY:
            product_points.append(
                qm.PointStruct(
                    id=product_id, vector={VECTOR_NAME: vector}, payload=job.payload
                )
            )
    qdrant.upsert(chunks_name, points=chunk_points, wait=True)
    if product_points:
        qdrant.upsert(products_name, points=product_points, wait=True)


def _delete_points(
    qdrant: QdrantClient, name: str, ids: list[Any], result: IndexResult
) -> None:
    if not ids:
        return
    try:
        qdrant.delete(name, points_selector=qm.PointIdsList(points=ids), wait=True)
    except Exception:
        logger.warning("Qdrant delete failed in '%s'; retried on the next run", name, exc_info=True)
        result.failures += len(ids)


# --- debug search (used by the CLI, not an API) -----------------------------------


@dataclass
class SearchHit:
    score: float
    product: Product
    payload: dict[str, Any] = field(default_factory=dict)


def search_products(
    session: Session,
    qdrant: QdrantClient,
    embedder: Embedder,
    query: str,
    *,
    limit: int = 5,
) -> list[SearchHit]:
    """Best products for a query: chunk search, available products only, best chunk wins."""
    response = qdrant.query_points(
        settings.qdrant_chunks_collection,
        query=embedder.embed_query(query),
        using=VECTOR_NAME,
        query_filter=qm.Filter(
            must_not=[
                qm.FieldCondition(
                    key="availability", match=qm.MatchValue(value="unavailable")
                )
            ]
        ),
        limit=SEARCH_CANDIDATES,
        with_payload=True,
    )
    best: dict[int, float] = {}
    for point in response.points:
        product_id = (point.payload or {}).get("product_id")
        if product_id is not None and point.score > best.get(product_id, float("-inf")):
            best[product_id] = point.score
    ranked = sorted(best.items(), key=lambda item: item[1], reverse=True)[:limit]
    if not ranked:
        return []
    products = {
        p.id: p
        for p in session.scalars(
            select(Product)
            .where(Product.id.in_([pid for pid, _ in ranked]))
            .options(selectinload(Product.category), selectinload(Product.offers))
        )
    }
    return [
        SearchHit(score, products[pid], product_payload(products[pid]))
        for pid, score in ranked
        if pid in products
    ]
