"""GET endpoints for the onboarding steps, user shops and past purchases (BR-19)."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.catalog import Shop
from app.models.profile import (
    Budget,
    Category,
    FixedExpense,
    Income,
    Instalment,
    PastPurchase,
    user_shops,
)
from app.models.user import User


def _user(db, email: str) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _shops(db) -> tuple[Shop, Shop, Shop]:
    first = Shop(name="Setup Shop A", slug="setup-shop-a", base_url="https://a.test", domain="a.test")
    second = Shop(name="Setup Shop B", slug="setup-shop-b", base_url="https://b.test", domain="b.test")
    inactive = Shop(
        name="Setup Shop Off",
        slug="setup-shop-off",
        base_url="https://off.test",
        domain="off.test",
        is_active=False,
    )
    db.add_all([first, second, inactive])
    db.flush()
    return first, second, inactive


# ---------- GET /profile, /finances, /budget ----------


def test_get_profile_empty_then_saved(client, db):
    _, headers = _user(db, "setup-profile@example.com")

    empty = client.get("/api/v1/profile", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["full_name"] is None

    saved = client.put(
        "/api/v1/profile",
        headers=headers,
        json={"full_name": "Meriem Ben", "city": "Tunis", "phone": "+216", "status": "student"},
    )
    assert saved.status_code == 200

    body = client.get("/api/v1/profile", headers=headers).json()
    assert body["full_name"] == "Meriem Ben"
    assert body["city"] == "Tunis"
    assert body["status"] == "student"


def test_get_finances_returns_saved_rows_in_order(client, db):
    user, headers = _user(db, "setup-finances@example.com")
    db.add_all(
        [
            Income(user_id=user.id, label="Salary", amount=Decimal("1500")),
            Income(user_id=user.id, label="Other income", amount=Decimal("200")),
            FixedExpense(user_id=user.id, label="Rent", amount=Decimal("400")),
            Instalment(
                user_id=user.id,
                label="Phone",
                monthly_amount=Decimal("120"),
                debit_day=5,
                months_count=6,
                # Started this month, so there are payments left whatever today is.
                start_date=date.today().replace(day=1),
            ),
        ]
    )
    db.flush()
    db.expire_all()

    response = client.get("/api/v1/finances", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert [item["label"] for item in body["incomes"]] == ["Salary", "Other income"]
    assert Decimal(body["expenses"][0]["amount"]) == Decimal("400")
    # Instalments come back as months left + payment day (what the wizard asks).
    instalment = body["instalments"][0]
    assert instalment["label"] == "Phone" and instalment["debit_day"] == 5
    assert instalment["months_left"] in (5, 6)  # 5 once this month's 5th has passed


def test_get_budget_is_null_until_saved(client, db):
    user, headers = _user(db, "setup-budget@example.com")

    assert client.get("/api/v1/budget", headers=headers).json() is None

    db.add(
        Budget(
            user_id=user.id,
            starting_balance=Decimal("600"),
            payday_amount=Decimal("800"),
            payday_day=27,
            savings=Decimal("150"),
            payment_methods=["card"],
        )
    )
    db.flush()
    db.expire_all()

    body = client.get("/api/v1/budget", headers=headers).json()
    assert body["payday_day"] == 27
    assert Decimal(body["savings"]) == Decimal("150")
    assert body["payment_methods"] == ["card"]


# ---------- /me/shops ----------


def test_my_shops_replace_dedupes_and_is_isolated(client, db):
    first_user, first_headers = _user(db, "setup-shops-1@example.com")
    _, second_headers = _user(db, "setup-shops-2@example.com")
    first, second, _ = _shops(db)

    assert client.get("/api/v1/me/shops", headers=first_headers).json() == {"shop_ids": []}

    response = client.put(
        "/api/v1/me/shops",
        headers=first_headers,
        json={"shop_ids": [second.id, first.id, first.id]},
    )
    assert response.status_code == 200
    # No scan yet: the scan screen starts the first one, so no rescan.
    not_needed = {"status": "not_needed", "job_id": None}
    assert response.json() == {"shop_ids": sorted([first.id, second.id]), "rescan": not_needed}

    replaced = client.put("/api/v1/me/shops", headers=first_headers, json={"shop_ids": [first.id]})
    assert replaced.json() == {"shop_ids": [first.id], "rescan": not_needed}
    assert client.get("/api/v1/me/shops", headers=second_headers).json() == {"shop_ids": []}
    assert list(
        db.scalars(select(user_shops.c.shop_id).where(user_shops.c.user_id == first_user.id))
    ) == [first.id]


@pytest.mark.parametrize("which", ["inactive", "unknown"])
def test_my_shops_rejects_unsupported_shops_without_changes(client, db, which):
    _, headers = _user(db, f"setup-shops-bad-{which}@example.com")
    first, _, inactive = _shops(db)
    client.put("/api/v1/me/shops", headers=headers, json={"shop_ids": [first.id]})

    bad_id = inactive.id if which == "inactive" else 999999
    response = client.put("/api/v1/me/shops", headers=headers, json={"shop_ids": [bad_id]})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SHOP_NOT_SUPPORTED"
    assert client.get("/api/v1/me/shops", headers=headers).json() == {"shop_ids": [first.id]}


# ---------- /me/past-purchases ----------


def test_past_purchases_replace_and_read(client, db):
    user, headers = _user(db, "setup-past@example.com")
    category = Category(name="Setup past category")
    db.add(category)
    db.add(PastPurchase(user_id=user.id, label="Old phone"))
    db.flush()

    response = client.put(
        "/api/v1/me/past-purchases",
        headers=headers,
        json={
            "items": [
                {"label": "  Laptop  ", "amount": "1800", "category_id": category.id},
                {"label": "Headphones"},
            ]
        },
    )

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["label"] for item in items] == ["Laptop", "Headphones"]
    assert Decimal(items[0]["amount"]) == Decimal("1800")
    assert items[1]["amount"] is None
    assert client.get("/api/v1/me/past-purchases", headers=headers).json()["items"] == items


def test_past_purchases_validation(client, db):
    _, headers = _user(db, "setup-past-bad@example.com")

    unknown_category = client.put(
        "/api/v1/me/past-purchases",
        headers=headers,
        json={"items": [{"label": "Laptop", "category_id": 999999}]},
    )
    empty_label = client.put(
        "/api/v1/me/past-purchases", headers=headers, json={"items": [{"label": "   "}]}
    )
    negative = client.put(
        "/api/v1/me/past-purchases",
        headers=headers,
        json={"items": [{"label": "Laptop", "amount": "-1"}]},
    )

    assert unknown_category.status_code == 422
    assert unknown_category.json()["error"]["code"] == "CATEGORY_NOT_FOUND"
    assert empty_label.status_code == 422
    assert negative.status_code == 422


# ---------- Authentication ----------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/profile"),
        ("get", "/api/v1/finances"),
        ("get", "/api/v1/budget"),
        ("get", "/api/v1/me/shops"),
        ("put", "/api/v1/me/shops"),
        ("get", "/api/v1/me/past-purchases"),
        ("put", "/api/v1/me/past-purchases"),
    ],
)
def test_new_endpoints_require_authentication(client, method, path):
    if method == "get":
        response = client.get(path)
    else:
        body = {"shop_ids": []} if path.endswith("/shops") else {"items": []}
        response = client.put(path, json=body)

    assert response.status_code == 401