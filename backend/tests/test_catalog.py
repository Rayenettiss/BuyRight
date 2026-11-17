from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Category
from scripts.adapters.demo import OFFERS
from scripts.seed_catalog import seed


def _catalog(db):
    category = Category(name="Catalog test category")
    shop = Shop(name="Test Shop", slug="test-shop", base_url="https://shop.test", domain="shop.test")
    db.add_all([category, shop])
    db.flush()
    product = Product(catalog_key="test-laptop", name="Test laptop", brand="Acme", category_id=category.id)
    db.add(product)
    db.flush()
    return category, shop, product


def test_create_product_shop_and_multiple_offers(db):
    _, shop, product = _catalog(db)
    db.add_all([
        ProductOffer(product_id=product.id, shop_id=shop.id, external_id="sku-1", price=Decimal("1000.000"), product_url="https://shop.test/1"),
        ProductOffer(product_id=product.id, shop_id=shop.id, external_id="sku-2", price=Decimal("1100.000"), product_url="https://shop.test/2"),
    ])
    db.flush()
    assert db.scalar(select(func.count()).select_from(ProductOffer).where(ProductOffer.product_id == product.id)) == 2


def test_catalog_api_returns_offers_and_paginates(client, db):
    category, shop, product = _catalog(db)
    db.add_all([
        ProductOffer(product_id=product.id, shop_id=shop.id, external_id="sku-1", price=Decimal("1000.000"), product_url="https://shop.test/1"),
        ProductOffer(product_id=product.id, shop_id=shop.id, external_id="sku-2", price=Decimal("1100.000"), product_url="https://shop.test/2"),
    ])
    second = Product(catalog_key="second-test", name="Second laptop", brand="Other", category_id=category.id)
    db.add(second)
    db.flush()

    first_page = client.get("/api/v1/catalog/products", params={"page": 1, "page_size": 1, "category_id": category.id, "search": "Acme"})
    assert first_page.status_code == 200
    assert first_page.json()["total"] == 1
    assert len(first_page.json()["items"][0]["offers"]) == 2
    assert first_page.json()["items"][0]["offers"][0]["shop"]["slug"] == "test-shop"
    second_page = client.get(
        "/api/v1/catalog/products",
        params={"page": 2, "page_size": 1, "category_id": category.id},
    )
    assert second_page.json()["items"][0]["catalog_key"] == "second-test"


def test_catalog_api_search_filter_and_products_without_offers(client, db):
    category, _, product = _catalog(db)
    empty = Product(catalog_key="offerless", name="Offerless", brand="Acme", category_id=category.id)
    db.add(empty)
    db.flush()
    response = client.get("/api/v1/catalog/products", params={"category_id": category.id, "search": "Acme"})
    assert response.status_code == 200
    assert response.json()["total"] == 2
    assert all(p["offers"] == [] for p in response.json()["items"])
    assert client.get(f"/api/v1/catalog/products/{product.id}").status_code == 200
    assert client.get("/api/v1/catalog/shops").status_code == 200


def test_catalog_api_not_found_and_invalid_parameters(client):
    not_found = client.get("/api/v1/catalog/products/999999")
    assert not_found.status_code == 404
    assert not_found.json() == {"error": {"code": "PRODUCT_NOT_FOUND", "message": "Product not found"}}
    assert client.get("/api/v1/catalog/products/0").status_code == 422
    invalid = client.get("/api/v1/catalog/products", params={"page": 0})
    assert invalid.status_code == 422
    assert "error" in invalid.json()


def test_invalid_product_offer_constraints(db):
    category, shop, product = _catalog(db)
    db.add(ProductOffer(product_id=product.id, shop_id=shop.id, external_id="bad", price=Decimal("-1"), product_url="https://shop.test/bad"))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_deleting_shop_cascades_to_offers(db):
    _, shop, product = _catalog(db)
    offer = ProductOffer(product_id=product.id, shop_id=shop.id, external_id="cascade", price=Decimal("5"), product_url="https://shop.test")
    db.add(offer)
    db.flush()
    offer_id = offer.id
    db.delete(shop)
    db.flush()
    assert db.scalar(
        select(func.count()).select_from(ProductOffer).where(ProductOffer.id == offer_id)
    ) == 0


def test_seed_is_idempotent(db):
    seed(db)
    counts_first = (
        db.scalar(select(func.count()).select_from(Shop)),
        db.scalar(select(func.count()).select_from(Product)),
        db.scalar(select(func.count()).select_from(ProductOffer)),
    )
    seed(db)
    counts_second = (
        db.scalar(select(func.count()).select_from(Shop)),
        db.scalar(select(func.count()).select_from(Product)),
        db.scalar(select(func.count()).select_from(ProductOffer)),
    )
    assert counts_first == counts_second
    assert counts_first[0] >= 3 and counts_first[2] >= 5


def test_seed_marks_removed_demo_offers_unavailable(db, monkeypatch):
    seed(db)
    removed = "demo:dell-3520-16-1tb"
    monkeypatch.setattr(
        "scripts.seed_catalog.DemoAdapter.offers",
        lambda self: [offer for offer in OFFERS if offer.external_id != removed],
    )
    seed(db)
    offer = db.scalar(select(ProductOffer).where(ProductOffer.external_id == removed))
    assert offer is not None
    assert offer.availability == "unavailable"
    assert offer.last_checked_at is not None


def test_catalog_api_lists_categories_sorted_by_name(client, db):
    db.add_all([Category(name="Zz categories test"), Category(name="Aa categories test")])
    db.flush()

    response = client.get("/api/v1/catalog/categories")

    assert response.status_code == 200
    body = response.json()
    names = [category["name"] for category in body]
    assert names.index("Aa categories test") < names.index("Zz categories test")
    assert all(set(category) == {"id", "name"} for category in body)
