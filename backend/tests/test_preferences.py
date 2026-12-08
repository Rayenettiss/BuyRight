from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.profile import Category, WantedProduct
from app.models.user import User


def _user(db, email: str) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _categories(db) -> tuple[Category, Category]:
    first = Category(name="Preferences Laptops")
    second = Category(name="Preferences Audio")
    db.add_all([first, second])
    db.flush()
    return first, second


def _payload(category_id: int) -> dict:
    return {
        "categories": [category_id],
        "wanted_products": [
            {
                "category_id": category_id,
                "label": "Gaming laptop",
                "price_min": "2000.000",
                "price_max": "3500.000",
            }
        ],
    }


def test_get_preferences_empty(client, db):
    _, headers = _user(db, "empty-preferences@example.com")

    response = client.get("/api/v1/preferences", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"categories": [], "wanted_products": []}


def test_get_preferences_with_categories_and_wanted_products(client, db):
    user, headers = _user(db, "populated-preferences@example.com")
    first, second = _categories(db)
    user.categories = [first, second]
    user.wanted_products = [
        WantedProduct(
            category_id=first.id,
            label="Gaming laptop",
            price_min=Decimal("2000.000"),
            price_max=Decimal("3500.000"),
        ),
        WantedProduct(category_id=second.id, label="Headphones"),
    ]
    db.flush()

    response = client.get("/api/v1/preferences", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert [category["id"] for category in body["categories"]] == [first.id, second.id]
    assert len(body["wanted_products"]) == 2
    laptop = body["wanted_products"][0]
    assert laptop["category_id"] == first.id
    assert laptop["label"] == "Gaming laptop"
    assert Decimal(laptop["price_min"]) == Decimal("2000.000")
    assert Decimal(laptop["price_max"]) == Decimal("3500.000")


def test_put_replaces_preferences_and_is_idempotent(client, db):
    user, headers = _user(db, "replace-preferences@example.com")
    first, second = _categories(db)
    user.categories = [second]
    user.wanted_products = [WantedProduct(category_id=second.id, label="Old item")]
    db.flush()
    body = {
        "categories": [first.id, second.id],
        "wanted_products": [
            _payload(first.id)["wanted_products"][0],
            {"category_id": second.id, "label": "Headphones"},
        ],
    }

    first_put = client.put("/api/v1/preferences", headers=headers, json=body)
    second_put = client.put("/api/v1/preferences", headers=headers, json=body)

    assert first_put.status_code == second_put.status_code == 200
    assert first_put.json() == second_put.json()
    assert [item["label"] for item in first_put.json()["wanted_products"]] == [
        "Gaming laptop",
        "Headphones",
    ]


def test_put_rejects_invalid_category_ids_without_changes(client, db):
    _, headers = _user(db, "invalid-category-preferences@example.com")

    response = client.put(
        "/api/v1/preferences",
        headers=headers,
        json={"categories": [999999], "wanted_products": []},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_CATEGORY_IDS"
    assert client.get("/api/v1/preferences", headers=headers).json() == {
        "categories": [],
        "wanted_products": [],
    }


def test_put_rejects_nonexistent_wanted_product_category(client, db):
    _, headers = _user(db, "invalid-wanted-category@example.com")

    response = client.put(
        "/api/v1/preferences",
        headers=headers,
        json={
            "categories": [],
            "wanted_products": [{"category_id": 999999, "label": "Laptop"}],
        },
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_CATEGORY_IDS"


def test_put_rejects_duplicate_category_ids(client, db):
    _, headers = _user(db, "duplicate-category-preferences@example.com")
    first, _ = _categories(db)

    response = client.put(
        "/api/v1/preferences",
        headers=headers,
        json={"categories": [first.id, first.id], "wanted_products": []},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "DUPLICATE_CATEGORY_IDS"


def test_put_rejects_inverted_price_range(client, db):
    _, headers = _user(db, "invalid-range-preferences@example.com")
    first, _ = _categories(db)
    body = _payload(first.id)
    body["wanted_products"][0].update(price_min="3500.000", price_max="2000.000")

    response = client.put("/api/v1/preferences", headers=headers, json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize(
    ("label", "price_min"),
    [("   ", "0"), ("Laptop", "-1")],
)
def test_put_validates_labels_and_nonnegative_prices(client, db, label, price_min):
    _, headers = _user(db, f"invalid-field-{abs(hash((label, price_min)))}@example.com")
    category, _ = _categories(db)
    body = {
        "categories": [category.id],
        "wanted_products": [
            {
                "category_id": category.id,
                "label": label,
                "price_min": price_min,
            }
        ],
    }

    response = client.put("/api/v1/preferences", headers=headers, json=body)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_preferences_are_isolated_between_users(client, db):
    first_user, first_headers = _user(db, "first-preferences@example.com")
    second_user, second_headers = _user(db, "second-preferences@example.com")
    category, _ = _categories(db)

    forged_user_id = _payload(category.id)
    forged_user_id["user_id"] = second_user.id
    forged = client.put(
        "/api/v1/preferences", headers=first_headers, json=forged_user_id
    )
    assert forged.status_code == 422

    updated = client.put(
        "/api/v1/preferences", headers=first_headers, json=_payload(category.id)
    )
    second_before = client.get("/api/v1/preferences", headers=second_headers)
    second_update = client.put(
        "/api/v1/preferences",
        headers=second_headers,
        json={"categories": [], "wanted_products": []},
    )
    first_after = client.get("/api/v1/preferences", headers=first_headers)

    assert updated.status_code == second_update.status_code == 200
    assert second_before.json() == {"categories": [], "wanted_products": []}
    assert first_after.json() == {k: v for k, v in updated.json().items() if k != "rescan"}
    assert (
        db.scalar(
            select(WantedProduct.user_id).where(
                WantedProduct.label == "Gaming laptop"
            )
        )
        == first_user.id
    )


def test_put_rolls_back_all_changes_on_commit_error(client, db, monkeypatch):
    user, headers = _user(db, "rollback-preferences@example.com")
    first, second = _categories(db)
    initial = {"categories": [first.id], "wanted_products": []}
    assert client.put("/api/v1/preferences", headers=headers, json=initial).status_code == 200

    commit = db.commit

    def fail_commit():
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(db, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        client.put(
            "/api/v1/preferences",
            headers=headers,
            json=_payload(second.id),
        )
    monkeypatch.setattr(db, "commit", commit)

    restored = client.get("/api/v1/preferences", headers=headers)
    assert restored.status_code == 200
    assert [item["id"] for item in restored.json()["categories"]] == [first.id]
    assert restored.json()["wanted_products"] == []
    assert db.scalar(select(WantedProduct.id).where(WantedProduct.user_id == user.id)) is None


@pytest.mark.parametrize("method", ["get", "put"])
def test_preferences_require_authentication(client, method):
    if method == "get":
        response = client.get("/api/v1/preferences")
    else:
        response = client.put(
            "/api/v1/preferences",
            json={"categories": [], "wanted_products": []},
        )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"


def test_wanted_product_category_need_not_be_selected(client, db):
    _, headers = _user(db, "independent-preferences@example.com")
    selected, wanted_category = _categories(db)
    response = client.put(
        "/api/v1/preferences",
        headers=headers,
        json={
            "categories": [selected.id],
            "wanted_products": [{"category_id": wanted_category.id, "label": "Speakers"}],
        },
    )

    assert response.status_code == 200
    assert response.json()["categories"][0]["id"] == selected.id
    assert response.json()["wanted_products"][0]["category_id"] == wanted_category.id


def test_deleting_wanted_products_category_preserves_product_without_category(
    client, db
):
    _, headers = _user(db, "deleted-category-preferences@example.com")
    selected, wanted_category = _categories(db)
    response = client.put(
        "/api/v1/preferences",
        headers=headers,
        json={
            "categories": [selected.id],
            "wanted_products": [
                {"category_id": wanted_category.id, "label": "Speakers"}
            ],
        },
    )
    assert response.status_code == 200

    db.delete(wanted_category)
    db.flush()
    db.expire_all()
    response = client.get("/api/v1/preferences", headers=headers)

    assert response.status_code == 200
    assert response.json()["wanted_products"][0]["label"] == "Speakers"
    assert response.json()["wanted_products"][0]["category_id"] is None
