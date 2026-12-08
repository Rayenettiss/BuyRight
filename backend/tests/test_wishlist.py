"""Wishlist (M6-06): save, list with today's verdict, price change, remove.

Budget used: wallet 1000 DT, 800 DT on payday, no limit.
  - "Phone"  500 DT  → in budget
  - "Laptop" 1500 DT → stretch
"""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, user_categories
from app.models.user import User
from app.models.wishlist import WishlistItem

URL = "/api/v1/wishlist"


def _user(db, email: str, *, budget: bool = True) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    if budget:
        db.add(Income(user_id=user.id, label="Salary", amount=Decimal("0")))
        db.add(
            Budget(
                user_id=user.id,
                starting_balance=Decimal("1000"),
                payday_amount=Decimal("800"),
                payday_day=27,
                savings=Decimal("0"),
                monthly_purchase_limit=None,
                max_instalment=Decimal("0"),
            )
        )
        db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def catalog(db):
    phones = Category(name="M606 Phones")
    laptops = Category(name="M606 Laptops")
    shop = Shop(name="M606 Shop", slug="m606", base_url="https://m606.test", domain="m606.test")
    db.add_all([phones, laptops, shop])
    db.flush()

    def product(key: str, category: Category, price: str, availability: str = "in_stock"):
        item = Product(
            catalog_key=f"m606-{key}",
            name=f"M606 {key}",
            category_id=category.id,
            image_url=f"https://img.test/{key}.jpg",
        )
        db.add(item)
        db.flush()
        offer = ProductOffer(
            product_id=item.id,
            shop_id=shop.id,
            external_id=f"m606-{key}",
            price=Decimal(price),
            product_url=f"https://m606.test/{key}",
            availability=availability,
        )
        db.add(offer)
        db.flush()
        return item, offer

    phone, phone_offer = product("phone", phones, "500")
    laptop, laptop_offer = product("laptop", laptops, "1500")
    return {
        "phones": phones,
        "laptops": laptops,
        "phone": phone,
        "phone_offer": phone_offer,
        "laptop": laptop,
        "laptop_offer": laptop_offer,
    }


def _save(client, headers, product_id: int):
    return client.post(URL, headers=headers, json={"product_id": product_id})


# ---------- Auth ----------


def test_wishlist_needs_authentication(client):
    assert client.get(URL).status_code == 401
    assert client.post(URL, json={"product_id": 1}).status_code == 401


# ---------- POST /wishlist ----------


def test_save_product_keeps_its_price(client, db, catalog):
    user, headers = _user(db, "m606-save@example.com")

    response = _save(client, headers, catalog["phone"].id)

    assert response.status_code == 201
    assert response.json() == {"product_ids": [catalog["phone"].id]}
    item = db.scalar(select(WishlistItem).where(WishlistItem.user_id == user.id))
    assert item.saved_price == Decimal("500")
    assert item.saved_currency == "TND"


def test_saving_twice_is_harmless(client, db, catalog):
    user, headers = _user(db, "m606-twice@example.com")
    _save(client, headers, catalog["phone"].id)

    response = _save(client, headers, catalog["phone"].id)

    assert response.status_code == 200
    rows = db.scalars(select(WishlistItem).where(WishlistItem.user_id == user.id)).all()
    assert len(rows) == 1


def test_saving_an_unknown_product_is_not_found(client, db):
    _, headers = _user(db, "m606-unknown@example.com")

    response = _save(client, headers, 999999)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


def test_saving_feeds_the_users_categories(client, db, catalog):
    user, headers = _user(db, "m606-prefs@example.com")
    db.execute(user_categories.insert().values(user_id=user.id, category_id=catalog["phones"].id))
    db.flush()

    _save(client, headers, catalog["phone"].id)  # category already there: no duplicate
    _save(client, headers, catalog["laptop"].id)

    saved = set(
        db.scalars(
            select(user_categories.c.category_id).where(user_categories.c.user_id == user.id)
        ).all()
    )
    assert saved == {catalog["phones"].id, catalog["laptops"].id}


# ---------- GET /wishlist ----------


def test_empty_wishlist(client, db):
    _, headers = _user(db, "m606-empty@example.com")

    response = client.get(URL, headers=headers)

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "has_budget": True}


def test_list_shows_verdict_how_to_buy_and_why(client, db, catalog):
    _, headers = _user(db, "m606-list@example.com")
    _save(client, headers, catalog["phone"].id)
    _save(client, headers, catalog["laptop"].id)

    body = client.get(URL, headers=headers).json()

    assert body["total"] == 2
    laptop, phone = body["items"]  # newest saved first
    assert laptop["product_id"] == catalog["laptop"].id
    assert laptop["verdict"] == "stretch"
    assert phone["verdict"] == "in_budget"
    assert phone["available"] is True
    assert phone["shop_name"] == "M606 Shop"
    assert phone["product_url"] == "https://m606.test/phone"
    assert phone["price_changed"] is False
    assert phone["score"] is not None
    assert isinstance(phone["reasons"], list)


def test_list_warns_when_the_price_changed(client, db, catalog):
    _, headers = _user(db, "m606-price@example.com")
    _save(client, headers, catalog["phone"].id)
    catalog["phone_offer"].price = Decimal("420")
    db.flush()

    item = client.get(URL, headers=headers).json()["items"][0]

    assert Decimal(item["saved_price"]) == Decimal("500")
    assert Decimal(item["price"]) == Decimal("420")
    assert Decimal(item["price_change"]) == Decimal("-80")
    assert item["price_changed"] is True


def test_unavailable_product_stays_in_the_wishlist(client, db, catalog):
    _, headers = _user(db, "m606-gone@example.com")
    _save(client, headers, catalog["phone"].id)
    catalog["phone_offer"].availability = "unavailable"
    db.flush()

    item = client.get(URL, headers=headers).json()["items"][0]

    assert item["available"] is False
    assert item["price"] is None
    assert item["verdict"] is None
    assert Decimal(item["saved_price"]) == Decimal("500")


def test_no_verdict_without_a_budget(client, db, catalog):
    _, headers = _user(db, "m606-nobudget@example.com", budget=False)
    _save(client, headers, catalog["phone"].id)

    body = client.get(URL, headers=headers).json()

    assert body["has_budget"] is False
    assert body["items"][0]["verdict"] is None


def test_list_shows_only_own_items(client, db, catalog):
    _, headers = _user(db, "m606-mine@example.com")
    _, other_headers = _user(db, "m606-theirs@example.com")
    _save(client, other_headers, catalog["phone"].id)

    assert client.get(URL, headers=headers).json()["total"] == 0


def test_ids_lists_saved_products(client, db, catalog):
    _, headers = _user(db, "m606-ids@example.com")
    _save(client, headers, catalog["laptop"].id)
    _save(client, headers, catalog["phone"].id)

    response = client.get(f"{URL}/ids", headers=headers)

    assert response.json() == {
        "product_ids": sorted([catalog["phone"].id, catalog["laptop"].id])
    }


# ---------- DELETE /wishlist/{product_id} ----------


def test_remove_product(client, db, catalog):
    _, headers = _user(db, "m606-remove@example.com")
    _save(client, headers, catalog["phone"].id)

    response = client.delete(f"{URL}/{catalog['phone'].id}", headers=headers)

    assert response.status_code == 204
    assert client.get(URL, headers=headers).json()["total"] == 0


def test_remove_a_product_not_in_the_wishlist(client, db, catalog):
    _, headers = _user(db, "m606-notsaved@example.com")

    response = client.delete(f"{URL}/{catalog['phone'].id}", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "WISHLIST_ITEM_NOT_FOUND"


def test_cannot_remove_another_users_item(client, db, catalog):
    _, headers = _user(db, "m606-delmine@example.com")
    other, other_headers = _user(db, "m606-deltheirs@example.com")
    _save(client, other_headers, catalog["phone"].id)

    assert client.delete(f"{URL}/{catalog['phone'].id}", headers=headers).status_code == 404
    assert db.scalar(select(WishlistItem).where(WishlistItem.user_id == other.id)) is not None
