"""Search history (M6-05): recording a search, listing, opening, deleting.

Budget used: wallet 1000 DT, 800 DT on payday, no limit.
  - "Phone"  500 DT  → in budget
  - "Laptop" 1500 DT → stretch
"""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income
from app.models.search import SearchHistory, SearchResult, SearchType
from app.models.user import User
from app.services import search_history as service

URL = "/api/v1/search-history"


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
    category = Category(name="M605 Things")
    shop = Shop(name="M605 Shop", slug="m605", base_url="https://m605.test", domain="m605.test")
    db.add_all([category, shop])
    db.flush()

    def product(key: str, price: str, availability: str = "in_stock") -> Product:
        item = Product(catalog_key=f"m605-{key}", name=f"M605 {key}", category_id=category.id)
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"m605-{key}",
                price=Decimal(price),
                product_url=f"https://m605.test/{key}",
                availability=availability,
            )
        )
        db.flush()
        return item

    return {
        "category": category,
        "phone": product("phone", "500"),
        "laptop": product("laptop", "1500"),
        "gone": product("gone", "200", availability="unavailable"),
    }


# ---------- Recording (called by the search endpoint, M6-04) ----------


def test_create_text_search_uses_query_as_label(db):
    user, _ = _user(db, "m605-create@example.com")

    search_id = service.create_search(db, user, query="  wireless   headphones  ")

    search = db.get(SearchHistory, search_id)
    assert search.user_id == user.id
    assert search.type is SearchType.TEXT
    assert search.query == "wireless headphones"
    assert search.label == "wireless headphones"
    assert search.result_count == 0


def test_text_search_needs_a_query(db):
    user, _ = _user(db, "m605-noquery@example.com")

    with pytest.raises(AppError) as error:
        service.create_search(db, user, query="   ")

    assert error.value.code == "SEARCH_QUERY_REQUIRED"


def test_photo_search_keeps_a_label_and_no_query(db):
    user, _ = _user(db, "m605-photo@example.com")

    labelled = service.create_search(db, user, type=SearchType.PHOTO, label="black leather jacket")
    unlabelled = service.create_search(db, user, type=SearchType.PHOTO)

    assert db.get(SearchHistory, labelled).label == "black leather jacket"
    assert db.get(SearchHistory, labelled).query is None
    assert db.get(SearchHistory, unlabelled).label == "Photo search"


def test_save_results_stores_rank_and_price_and_replaces_previous(db, catalog):
    user, _ = _user(db, "m605-save@example.com")
    search_id = service.create_search(db, user, query="m605")
    phone, laptop = catalog["phone"], catalog["laptop"]

    # Instant results, then the live finds re-rank the list.
    service.save_search_results(db, search_id, [phone.id])
    service.save_search_results(db, search_id, [laptop.id, phone.id, laptop.id, 999999], total=7)

    rows = db.scalars(
        select(SearchResult).where(SearchResult.search_id == search_id).order_by(SearchResult.rank)
    ).all()
    assert [(row.product_id, row.rank) for row in rows] == [(laptop.id, 1), (phone.id, 2)]
    assert rows[0].price_at_search == Decimal("1500")
    assert db.get(SearchHistory, search_id).result_count == 7


def test_save_results_caps_stored_results(db, catalog, monkeypatch):
    monkeypatch.setattr(service, "MAX_STORED_RESULTS", 1)
    user, _ = _user(db, "m605-cap@example.com")
    search_id = service.create_search(db, user, query="m605")

    service.save_search_results(db, search_id, [catalog["phone"].id, catalog["laptop"].id])

    assert len(db.scalars(select(SearchResult).where(SearchResult.search_id == search_id)).all()) == 1
    assert db.get(SearchHistory, search_id).result_count == 2


def test_unavailable_product_is_stored_without_a_price(db, catalog):
    user, _ = _user(db, "m605-gone@example.com")
    search_id = service.create_search(db, user, query="m605")

    service.save_search_results(db, search_id, [catalog["gone"].id])

    row = db.scalar(select(SearchResult).where(SearchResult.search_id == search_id))
    assert row.price_at_search is None


# ---------- GET /search-history ----------


def test_list_needs_authentication(client):
    assert client.get(URL).status_code == 401


def test_list_is_empty_for_a_new_user(client, db):
    _, headers = _user(db, "m605-empty@example.com")

    response = client.get(URL, headers=headers)

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "page": 1, "page_size": 20}


def test_list_shows_only_own_searches_newest_first(client, db):
    user, headers = _user(db, "m605-list@example.com")
    other, _ = _user(db, "m605-other@example.com")
    first = service.create_search(db, user, query="laptop")
    second = service.create_search(db, user, type=SearchType.PHOTO, label="white sneakers")
    service.create_search(db, other, query="not mine")

    response = client.get(URL, headers=headers)

    body = response.json()
    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [second, first]
    assert body["items"][0]["type"] == "photo"
    assert body["items"][0]["label"] == "white sneakers"
    assert body["items"][1]["query"] == "laptop"


def test_list_is_paged(client, db):
    user, headers = _user(db, "m605-paged@example.com")
    ids = [service.create_search(db, user, query=f"query {n}") for n in range(3)]

    response = client.get(URL, headers=headers, params={"page": 2, "page_size": 2})

    body = response.json()
    assert body["total"] == 3
    assert [item["id"] for item in body["items"]] == [ids[0]]


# ---------- GET /search-history/{id} ----------


def test_detail_returns_results_with_todays_verdict(client, db, catalog):
    user, headers = _user(db, "m605-detail@example.com")
    search_id = service.create_search(db, user, query="m605")
    service.save_search_results(
        db, search_id, [catalog["phone"].id, catalog["laptop"].id, catalog["gone"].id]
    )

    response = client.get(f"{URL}/{search_id}", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["label"] == "m605"
    assert body["result_count"] == 3
    assert body["has_budget"] is True
    phone, laptop, gone = body["results"]
    assert (phone["rank"], phone["verdict"], phone["shop_name"]) == (1, "in_budget", "M605 Shop")
    assert Decimal(phone["price"]) == Decimal("500")
    assert Decimal(phone["price_at_search"]) == Decimal("500")
    assert laptop["verdict"] == "stretch"
    assert gone["available"] is False
    assert gone["price"] is None
    assert gone["verdict"] is None


def test_detail_shows_price_change_since_the_search(client, db, catalog):
    user, headers = _user(db, "m605-price@example.com")
    search_id = service.create_search(db, user, query="m605")
    service.save_search_results(db, search_id, [catalog["phone"].id])
    offer = catalog["phone"].offers[0]
    offer.price = Decimal("450")
    db.flush()

    result = client.get(f"{URL}/{search_id}", headers=headers).json()["results"][0]

    assert Decimal(result["price_at_search"]) == Decimal("500")
    assert Decimal(result["price"]) == Decimal("450")


def test_detail_has_no_verdict_without_a_budget(client, db, catalog):
    user, headers = _user(db, "m605-nobudget@example.com", budget=False)
    search_id = service.create_search(db, user, query="m605")
    service.save_search_results(db, search_id, [catalog["phone"].id])

    body = client.get(f"{URL}/{search_id}", headers=headers).json()

    assert body["has_budget"] is False
    assert body["results"][0]["verdict"] is None


def test_detail_of_another_users_search_is_not_found(client, db):
    owner, _ = _user(db, "m605-owner@example.com")
    _, headers = _user(db, "m605-intruder@example.com")
    search_id = service.create_search(db, owner, query="private")

    response = client.get(f"{URL}/{search_id}", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SEARCH_NOT_FOUND"


# ---------- DELETE ----------


def test_delete_one_search(client, db, catalog):
    user, headers = _user(db, "m605-delete@example.com")
    kept = service.create_search(db, user, query="keep me")
    removed = service.create_search(db, user, query="remove me")
    service.save_search_results(db, removed, [catalog["phone"].id])

    response = client.delete(f"{URL}/{removed}", headers=headers)

    assert response.status_code == 204
    assert [item["id"] for item in client.get(URL, headers=headers).json()["items"]] == [kept]
    assert db.scalars(select(SearchResult).where(SearchResult.search_id == removed)).all() == []


def test_cannot_delete_another_users_search(client, db):
    owner, _ = _user(db, "m605-delowner@example.com")
    _, headers = _user(db, "m605-delintruder@example.com")
    search_id = service.create_search(db, owner, query="private")

    assert client.delete(f"{URL}/{search_id}", headers=headers).status_code == 404
    assert db.get(SearchHistory, search_id) is not None


def test_clear_history_only_clears_own_searches(client, db):
    user, headers = _user(db, "m605-clear@example.com")
    other, _ = _user(db, "m605-clearother@example.com")
    service.create_search(db, user, query="one")
    service.create_search(db, user, query="two")
    theirs = service.create_search(db, other, query="theirs")

    response = client.delete(URL, headers=headers)

    assert response.status_code == 204
    assert client.get(URL, headers=headers).json()["total"] == 0
    assert db.get(SearchHistory, theirs) is not None


def test_text_search_with_a_category_and_no_query_is_labelled_with_the_category(db, catalog):
    user, _ = _user(db, "m604-category-only@example.com")

    search_id = service.create_search(db, user, category_id=catalog["category"].id)

    search = db.get(SearchHistory, search_id)
    assert search.query is None
    assert search.label == "M605 Things"
    assert search.category_id == catalog["category"].id
    assert search.type is SearchType.TEXT


def test_text_search_with_an_unknown_category_and_no_query_is_refused(db):
    user, _ = _user(db, "m604-bad-category@example.com")

    with pytest.raises(AppError) as error:
        service.create_search(db, user, category_id=999_999_999)

    assert error.value.code == "SEARCH_QUERY_REQUIRED"
