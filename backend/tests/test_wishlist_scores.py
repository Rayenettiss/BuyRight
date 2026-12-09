"""Saved products raise the score of similar products (M7-07), through the API.

Money of the users: wallet 1000 DT, 800 DT on payday, no limit.

  - Phone A1  Aurora  500 DT  (the one that gets saved)
  - Phone A2  Aurora  520 DT  → same category, brand and price band
  - Phone B1  Borea   450 DT  → same category and price band, other brand
  - Phone B2  Borea  900 DT   → same category only
  - TV        Borea   600 DT  → other category

The user wants a phone priced above 5000 DT, so need_match of the phones is
60 (category yes, price range no) and there is room for the bonus.
"""

from decimal import Decimal

import pytest
from sqlalchemy import delete

from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, WantedProduct
from app.models.user import User

URL = "/api/v1/products"
WISHLIST = "/api/v1/wishlist"


@pytest.fixture(autouse=True)
def _whole_catalog(whole_catalog_scope: None) -> None:
    """These tests are not about the user's scope (see conftest)."""


@pytest.fixture(autouse=True)
def _no_vectors(db):
    """The boost must work without Qdrant and embeddings."""
    db.execute(delete(Product))
    db.flush()
    app.dependency_overrides[get_optional_qdrant] = lambda: None
    app.dependency_overrides[get_embedder] = lambda: None
    yield
    app.dependency_overrides.pop(get_optional_qdrant, None)
    app.dependency_overrides.pop(get_embedder, None)


@pytest.fixture
def catalog(db):
    phones = Category(name="M707 Phones")
    tvs = Category(name="M707 TVs")
    shop = Shop(
        name="M707 Shop", slug="m707", base_url="https://m707.test", domain="m707.test"
    )
    db.add_all([phones, tvs, shop])
    db.flush()

    def product(key: str, category: Category, brand: str, price: str) -> Product:
        item = Product(
            catalog_key=f"m707-{key}",
            name=f"M707 {key}",
            brand=brand,
            category_id=category.id,
            image_url=f"https://img.test/{key}.jpg",
        )
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"m707-{key}",
                price=Decimal(price),
                product_url=f"https://m707.test/{key}",
                availability="in_stock",
            )
        )
        db.flush()
        return item

    return {
        "phones": phones,
        "a1": product("A1", phones, "Aurora", "500"),
        "a2": product("A2", phones, "Aurora", "520"),
        "b1": product("B1", phones, "Borea", "450"),
        "b2": product("B2", phones, "Borea", "900"),
        "tv": product("TV", tvs, "Borea", "600"),
    }


def _user(db, email: str, catalog) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    db.add(Income(user_id=user.id, label="Salary", amount=Decimal("800")))
    db.add(
        Budget(
            user_id=user.id,
            starting_balance=Decimal("1000"),
            payday_day=27,
            savings=Decimal("0"),
            monthly_purchase_limit=None,
            max_instalment=Decimal("0"),
        )
    )
    db.add(
        WantedProduct(
            user_id=user.id,
            category_id=catalog["phones"].id,
            label="Some phone",
            price_min=Decimal("5000"),
            price_max=None,
        )
    )
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _list(client, headers) -> dict[str, dict]:
    response = client.get(URL, headers=headers)
    assert response.status_code == 200
    return {
        item["name"].removeprefix("M707 "): item for item in response.json()["items"]
    }


def _codes(item) -> list[str]:
    return [r["code"] for r in item["reasons"]]


def test_saving_a_product_raises_the_score_of_similar_ones_only(client, db, catalog):
    _, headers = _user(db, "m707-a@example.com", catalog)
    before = _list(client, headers)

    assert client.post(
        WISHLIST, headers=headers, json={"product_id": catalog["a1"].id}
    ).status_code in (200, 201)
    after = _list(client, headers)

    for name in before:
        assert after[name]["score"] >= before[name]["score"]
        assert (
            after[name]["verdict"] == before[name]["verdict"]
        )  # rule-based, untouched
    assert after["A2"]["score"] > before["A2"]["score"]  # same category, brand, band
    assert after["B1"]["score"] > before["B1"]["score"]  # same category and band
    assert after["B2"]["score"] > before["B2"]["score"]  # same category (affinity 50)
    assert after["TV"] == before["TV"]  # other category: nothing changes
    assert after["A1"] == before["A1"]  # a saved product does not boost itself
    assert "similar_to_wishlist" in _codes(after["A2"])
    assert "similar_to_wishlist" in _codes(after["B1"])
    assert "similar_to_wishlist" not in _codes(after["B2"])  # category only
    assert "similar_to_wishlist" not in _codes(before["A2"])
    assert next(
        r["text"] for r in after["A2"]["reasons"] if r["code"] == "similar_to_wishlist"
    ) == ("Similar to a product in your wishlist")
    # the detail page agrees with the list
    detail = client.get(f"{URL}/{catalog['a2'].id}", headers=headers).json()
    assert detail["score"] == after["A2"]["score"]
    assert detail["reasons"] == after["A2"]["reasons"]


def test_removing_the_saved_product_restores_the_scores(client, db, catalog):
    _, headers = _user(db, "m707-b@example.com", catalog)
    before = _list(client, headers)
    client.post(WISHLIST, headers=headers, json={"product_id": catalog["a1"].id})
    assert _list(client, headers) != before

    assert client.delete(
        f"{WISHLIST}/{catalog['a1'].id}", headers=headers
    ).status_code in (200, 204)

    assert _list(client, headers) == before


def test_another_users_wishlist_never_changes_my_scores(client, db, catalog):
    _, headers_a = _user(db, "m707-c@example.com", catalog)
    before = _list(client, headers_a)

    _, headers_b = _user(db, "m707-d@example.com", catalog)
    client.post(WISHLIST, headers=headers_b, json={"product_id": catalog["a1"].id})
    assert _list(client, headers_b)["A2"]["score"] > before["A2"]["score"]

    assert _list(client, headers_a) == before


def test_the_boost_does_not_need_vectors(client, db, catalog):
    # _no_vectors disables Qdrant and the embedder for every test of this file:
    # the reason is still there.
    _, headers = _user(db, "m707-e@example.com", catalog)
    client.post(WISHLIST, headers=headers, json={"product_id": catalog["a1"].id})
    assert "similar_to_wishlist" in _codes(_list(client, headers)["A2"])
