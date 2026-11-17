import math
from decimal import Decimal

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import delete, select

from app.core.config import settings
from app.models.catalog import Product, ProductChunk, ProductOffer, Shop
from app.models.profile import Category
from app.services.embedder import FakeEmbedder
from app.services.indexer import (
    IndexerError,
    chunk_point_id,
    index_catalog,
    product_payload,
    search_products,
)
from scripts.adapters.demo import DemoAdapter
from scripts.seed_catalog import seed

DELL = "Dell Inspiron 15 3520"
SAMSUNG = "Samsung Galaxy A35"
TCL = "TCL QLED 55C655"
BEKO = "Beko WTV 8744 XW"


@pytest.fixture(autouse=True)
def _empty_catalog(db):
    """Tests count products: ignore any catalog already committed in the dev database.

    Rolled back with the test transaction, like everything else done through `db`.
    """
    db.execute(delete(Product))
    db.flush()


@pytest.fixture
def qdrant():
    client = QdrantClient(":memory:")
    yield client
    client.close()


@pytest.fixture
def embedder():
    return FakeEmbedder()


def _points(qdrant, name):
    points, _ = qdrant.scroll(name, limit=1000, with_payload=True, with_vectors=True)
    return {p.id: p for p in points}


def _products(qdrant):
    return _points(qdrant, settings.qdrant_products_collection)


def _chunks(qdrant):
    return _points(qdrant, settings.qdrant_chunks_collection)


def _by_name(db, name):
    return db.scalar(select(Product).where(Product.name == name))


def _rows(db, product):
    return {
        r.chunk_idx: r
        for r in db.scalars(select(ProductChunk).where(ProductChunk.product_id == product.id))
    }


def _product(db, key, offers, **fields):
    """A product in its own category, with (price, availability) offers in a test shop."""
    category = db.scalar(select(Category).where(Category.name == "Index test"))
    if category is None:
        category = Category(name="Index test")
        db.add(category)
    shop = db.scalar(select(Shop).where(Shop.slug == "index-shop"))
    if shop is None:
        shop = Shop(name="Index shop", slug="index-shop", base_url="https://i.test", domain="i.test")
        db.add(shop)
    db.flush()
    product = Product(
        catalog_key=key,
        name=fields.pop("name", key),
        brand=fields.pop("brand", "Acme"),
        category_id=category.id,
        **fields,
    )
    db.add(product)
    db.flush()
    for n, (price, availability) in enumerate(offers):
        db.add(
            ProductOffer(
                product_id=product.id,
                shop_id=shop.id,
                external_id=f"{key}-{n}",
                price=Decimal(price),
                product_url=f"https://i.test/{key}/{n}",
                availability=availability,
            )
        )
    db.flush()
    db.expire(product, ["offers"])
    return product


def _run(db, qdrant, embedder, **kwargs):
    result = index_catalog(db, qdrant, embedder, **kwargs)
    db.flush()
    return result


def test_first_run_embeds_every_chunk_and_fills_both_collections(db, qdrant, embedder):
    seed(db)
    result = _run(db, qdrant, embedder)
    assert result.products_seen == 4
    assert result.chunks_embedded == 8  # identity + specs for each product
    assert result.chunks_unchanged == 0
    assert result.embedding_calls == 1
    assert embedder.passages_embedded == 8

    products, chunks = _products(qdrant), _chunks(qdrant)
    assert len(products) == 4
    assert len(chunks) == 8

    dell = _by_name(db, DELL)
    point = products[dell.id]
    assert set(point.vector) == {"text"}
    assert len(point.vector["text"]) == embedder.dim
    assert math.isclose(sum(x * x for x in point.vector["text"]), 1.0, rel_tol=1e-6)
    dell_shop_slugs = {
        offer.shop_slug
        for offer in DemoAdapter().offers()
        if offer.product_key == dell.catalog_key
    }
    assert dell_shop_slugs == {"spacenet", "tunisianet", "electro-tounes"}
    shop_ids = sorted(
        db.scalars(select(Shop.id).where(Shop.slug.in_(dell_shop_slugs)))
    )
    assert point.payload == {
        "category_id": dell.category_id,
        "category": "Laptops",
        "brand": "Dell",
        "price": 2199.0,
        "availability": "in_stock",
        "shop_ids": shop_ids,
    }
    assert chunks[chunk_point_id(dell.id, 1)].payload == {
        **point.payload,
        "product_id": dell.id,
        "chunk_type": "specs",
        "chunk_idx": 1,
    }
    identity = _rows(db, dell)[0]
    assert identity.embedding_model == embedder.model_name
    assert identity.embedded_at is not None
    # the products point holds the identity vector
    assert point.vector["text"] == chunks[chunk_point_id(dell.id, 0)].vector["text"]


def test_product_payload_has_distinct_sorted_shop_ids_from_offers(db):
    product = _product(db, "multi-shop-product", [])
    shops = {}
    for slug in ("mytek", "tunisianet"):
        shop = db.scalar(select(Shop).where(Shop.slug == slug))
        if shop is None:
            shop = Shop(
                name=slug.title(),
                slug=slug,
                base_url=f"https://{slug}.test",
                domain=f"{slug}.test",
            )
            db.add(shop)
            db.flush()
        shops[slug] = shop

    for index, slug in enumerate(("mytek", "tunisianet", "mytek")):
        db.add(
            ProductOffer(
                product_id=product.id,
                shop_id=shops[slug].id,
                external_id=f"multi-shop-{index}",
                price=Decimal("100.000"),
                product_url=f"https://{slug}.test/product/{index}",
                availability="in_stock",
            )
        )
    db.flush()
    db.expire(product, ["offers"])

    assert product_payload(product)["shop_ids"] == sorted(
        {shops["mytek"].id, shops["tunisianet"].id}
    )


def test_product_payload_has_no_shop_ids_when_product_has_no_offers(db):
    product = _product(db, "no-offer-product", [])

    assert product_payload(product)["shop_ids"] == []


def test_seed_availability_and_price(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    products = _products(qdrant)
    expected = {
        DELL: ("in_stock", 2199.0),
        SAMSUNG: ("unknown", 1399.0),
        TCL: ("in_stock", 2499.0),
        BEKO: ("unavailable", None),
    }
    for name, (availability, price) in expected.items():
        payload = products[_by_name(db, name).id].payload
        assert (payload["availability"], payload["price"]) == (availability, price)
    assert products[_by_name(db, BEKO).id].payload["shop_ids"] == []


def test_second_run_embeds_nothing(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    calls = embedder.calls
    result = _run(db, qdrant, embedder)
    assert result.chunks_embedded == 0
    assert result.embedding_calls == 0
    assert result.chunks_unchanged == 8
    assert result.payloads_updated == 0
    assert result.chunks_deleted == 0
    assert embedder.calls == calls


def test_editing_a_description_embeds_only_the_changed_chunk(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    dell = _by_name(db, DELL)
    specs_vector = _chunks(qdrant)[chunk_point_id(dell.id, 1)].vector["text"]
    dell.description = "Laptop fin et léger pour les études."
    db.flush()
    before = embedder.passages_embedded
    result = _run(db, qdrant, embedder)
    assert result.chunks_embedded == 1
    assert result.chunks_unchanged == 7
    assert embedder.passages_embedded == before + 1
    chunks = _chunks(qdrant)
    assert chunks[chunk_point_id(dell.id, 1)].vector["text"] == specs_vector
    assert "léger" in _rows(db, dell)[0].text
    assert _products(qdrant)[dell.id].vector["text"] == chunks[chunk_point_id(dell.id, 0)].vector["text"]


def test_price_change_updates_payloads_without_embedding(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    dell = _by_name(db, DELL)
    cheapest = db.scalar(
        select(ProductOffer).where(ProductOffer.product_id == dell.id).order_by(ProductOffer.price)
    )
    cheapest.price = Decimal("1999.500")
    db.flush()
    db.expire(dell, ["offers"])
    calls = embedder.calls
    result = _run(db, qdrant, embedder)
    assert result.chunks_embedded == 0
    assert embedder.calls == calls
    assert result.payloads_updated == 3  # 2 chunk points + the product point
    chunks = _chunks(qdrant)
    assert _products(qdrant)[dell.id].payload["price"] == 1999.5
    assert chunks[chunk_point_id(dell.id, 0)].payload["price"] == 1999.5
    assert chunks[chunk_point_id(dell.id, 1)].payload["price"] == 1999.5
    assert _run(db, qdrant, embedder).payloads_updated == 0


@pytest.mark.parametrize(
    ("offers", "availability", "price", "shops"),
    [
        pytest.param([("100.000", "unknown")], "unknown", 100.0, 1, id="unknown"),
        pytest.param(
            [("100.000", "unknown"), ("300.000", "in_stock")], "in_stock", 100.0, 1,
            id="in-stock-beats-unknown",
        ),
        pytest.param(
            [("50.000", "unavailable"), ("300.000", "in_stock")], "in_stock", 300.0, 1,
            id="unavailable-offer-never-sets-the-price",
        ),
        pytest.param(
            [("50.000", "unavailable"), ("60.000", "unavailable")], "unavailable", None, 1,
            id="all-unavailable",
        ),
        pytest.param([], "unavailable", None, 0, id="no-offer"),
    ],
)  # fmt: skip
def test_availability_and_price_rules(db, qdrant, embedder, offers, availability, price, shops):
    product = _product(db, "rule-product", offers)
    _run(db, qdrant, embedder)
    assert product.id in _products(qdrant)
    for points in (_products(qdrant), _chunks(qdrant)):
        for point in points.values():
            assert point.payload["availability"] == availability
            assert point.payload["price"] == price
            assert len(point.payload["shop_ids"]) == shops


def test_new_model_re_embeds_everything_and_dim_change_needs_recreate(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)

    result = _run(db, qdrant, FakeEmbedder(model_name="other-model", dim=16))
    assert result.chunks_embedded == 8
    assert {r.embedding_model for r in db.scalars(select(ProductChunk))} == {"other-model"}

    bigger = FakeEmbedder(model_name="third-model", dim=32)
    with pytest.raises(IndexerError, match="--recreate"):
        _run(db, qdrant, bigger)
    assert bigger.calls == 0

    result = _run(db, qdrant, bigger, recreate=True)
    assert result.chunks_embedded == 8
    for point in _chunks(qdrant).values():
        assert len(point.vector["text"]) == 32


def test_recreate_embeds_everything_again(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    result = _run(db, qdrant, embedder, recreate=True)
    assert result.chunks_embedded == 8
    assert len(_chunks(qdrant)) == 8


def test_removed_specs_delete_the_chunk_row_and_point(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    dell = _by_name(db, DELL)
    dell.specifications = None
    db.flush()
    result = _run(db, qdrant, embedder)
    assert result.chunks_deleted == 1
    assert result.chunks_embedded == 0
    assert set(_rows(db, dell)) == {0}
    chunks = _chunks(qdrant)
    assert chunk_point_id(dell.id, 1) not in chunks
    assert chunk_point_id(dell.id, 0) in chunks
    assert len(chunks) == 7


def test_deleted_product_is_removed_from_both_collections(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    tv = _by_name(db, TCL)
    db.delete(tv)
    db.flush()
    result = _run(db, qdrant, embedder)
    assert result.products_seen == 3
    assert result.products_deleted == 1
    assert result.chunks_deleted == 2
    products, chunks = _products(qdrant), _chunks(qdrant)
    assert tv.id not in products and len(products) == 3
    assert chunk_point_id(tv.id, 0) not in chunks and len(chunks) == 6


def test_empty_catalog_creates_collections_and_reports_zero(db, qdrant, embedder):
    result = _run(db, qdrant, embedder)
    assert (
        result.products_seen,
        result.chunks_embedded,
        result.chunks_unchanged,
        result.chunks_deleted,
        result.payloads_updated,
        result.embedding_calls,
    ) == (0, 0, 0, 0, 0, 0)
    assert qdrant.collection_exists(settings.qdrant_products_collection)
    assert qdrant.collection_exists(settings.qdrant_chunks_collection)
    assert embedder.calls == 0


def test_dry_run_writes_and_embeds_nothing(db, qdrant, embedder):
    seed(db)
    result = _run(db, qdrant, embedder, dry_run=True)
    assert result.dry_run
    assert result.chunks_embedded == 8
    assert result.embedding_calls == 1
    assert result.products_seen == 4
    assert embedder.calls == 0
    assert db.scalars(select(ProductChunk)).all() == []
    assert not qdrant.collection_exists(settings.qdrant_products_collection)
    assert not qdrant.collection_exists(settings.qdrant_chunks_collection)


def test_dry_run_after_a_real_run_changes_nothing(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    dell = _by_name(db, DELL)
    dell.description = "Autre description."
    db.flush()
    calls = embedder.calls
    result = _run(db, qdrant, embedder, dry_run=True)
    assert result.chunks_embedded == 1
    assert embedder.calls == calls
    assert "Autre" not in _rows(db, dell)[0].text
    assert len(_chunks(qdrant)) == 8


def test_qdrant_failure_leaves_chunks_unembedded_and_next_run_retries(
    db, qdrant, embedder, monkeypatch, caplog
):
    seed(db)
    monkeypatch.setattr(settings, "embedding_batch_size", 4)
    real_upsert = qdrant.upsert
    state = {"failed": False}

    def flaky(*args, **kwargs):
        if not state["failed"]:
            state["failed"] = True
            raise RuntimeError("qdrant is down")
        return real_upsert(*args, **kwargs)

    monkeypatch.setattr(qdrant, "upsert", flaky)
    with caplog.at_level("WARNING", logger="app.indexer"):
        result = _run(db, qdrant, embedder)
    assert any(r.name == "app.indexer" for r in caplog.records)
    assert result.failures == 4
    assert result.chunks_embedded == 4
    rows = list(db.scalars(select(ProductChunk)))
    assert len(rows) == 8
    assert sum(r.embedded_at is None for r in rows) == 4

    monkeypatch.undo()
    result = _run(db, qdrant, embedder)
    assert result.chunks_embedded == 4
    assert result.chunks_unchanged == 4
    assert result.failures == 0
    assert all(r.embedded_at is not None for r in db.scalars(select(ProductChunk)))
    assert len(_chunks(qdrant)) == 8


def test_chunk_missing_in_qdrant_is_embedded_again(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    dell = _by_name(db, DELL)
    qdrant.delete(settings.qdrant_chunks_collection, points_selector=[chunk_point_id(dell.id, 1)])
    result = _run(db, qdrant, embedder)
    assert result.chunks_embedded == 1
    assert len(_chunks(qdrant)) == 8


def test_long_description_gets_description_chunks_indexed(db, qdrant, embedder):
    text = "\n".join(
        " ".join(f"Phrase {p}-{i} décrit une caractéristique du produit." for i in range(15))
        for p in range(3)
    )
    product = _product(db, "long-one", [("10.000", "in_stock")], description=text)
    result = _run(db, qdrant, embedder)
    rows = _rows(db, product)
    assert result.chunks_embedded == len(rows) >= 3
    assert [r.chunk_type for r in rows.values()][:2] == ["identity", "description"]
    chunks = _chunks(qdrant)
    assert {chunks[chunk_point_id(product.id, i)].payload["chunk_idx"] for i in rows} == set(rows)


def test_query_helper_finds_the_matching_product_and_hides_unavailable(db, qdrant, embedder):
    seed(db)
    _run(db, qdrant, embedder)
    tv = _by_name(db, TCL)
    beko = _by_name(db, BEKO)

    hits = search_products(db, qdrant, embedder, _rows(db, tv)[0].text, limit=3)
    assert hits[0].product.id == tv.id
    assert hits[0].score == pytest.approx(1.0, abs=1e-5)
    assert hits[0].payload["availability"] == "in_stock"
    assert len({h.product.id for h in hits}) == len(hits) == 3  # one line per product

    hits = search_products(db, qdrant, embedder, _rows(db, beko)[0].text, limit=10)
    assert beko.id not in {h.product.id for h in hits}
    assert len(hits) == 3
