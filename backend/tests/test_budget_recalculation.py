"""Budget edit & recalculation tests (M5-05).

Verifies that editing incomes, instalments, balance, savings, or limits
immediately recomputes the financial summary (available, monthly remainder)
and every product verdict on subsequent requests.
"""

from decimal import Decimal

import pytest

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Category
from app.models.user import User


@pytest.fixture(autouse=True)
def _whole_catalog(whole_catalog_scope: None) -> None:
    """These tests are not about the user's scope (see conftest)."""


SEARCH = "ZZM505"


def _user(db, email: str) -> dict[str, str]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def catalog(db):
    category = Category(name="M505 Electronics")
    shop = Shop(name="M505 Shop", slug="m505-shop", base_url="https://m505.test", domain="m505.test")
    db.add_all([category, shop])
    db.flush()

    products = {}
    for key, name, price in [
        ("phone", "Phone", "500"),
        ("laptop", "Laptop", "1500"),
        ("tv", "TV", "3000"),
    ]:
        item = Product(
            catalog_key=f"m505-{key}",
            name=f"{SEARCH} {name}",
            brand="Acme",
            category_id=category.id,
            image_url=f"https://img.test/{key}.jpg",
        )
        db.add(item)
        db.flush()
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"m505-{key}",
                price=Decimal(price),
                product_url=f"https://m505.test/{key}",
                availability="in_stock",
            )
        )
        products[key] = item

    db.flush()
    return products


def _seed_budget(client, headers) -> None:
    assert (
        client.put(
            "/api/v1/finances",
            headers=headers,
            json={
                "incomes": [{"label": "Salary", "amount": "1500"}],
                "expenses": [{"label": "Rent", "amount": "500"}],
                "instalments": [],
                "salary_day": 27,
            },
        ).status_code
        == 200
    )
    assert (
        client.put(
            "/api/v1/budget",
            headers=headers,
            json={
                "starting_balance": "1000",
                "payday_amount": "800",
                "payday_day": 27,
                "savings": "0",
                "monthly_purchase_limit": "600",
                "max_instalment": "0",
                "payment_methods": ["card"],
            },
        ).status_code
        == 200
    )


def _verdicts(client, headers) -> dict[str, str | None]:
    response = client.get("/api/v1/products", headers=headers, params={"search": SEARCH})
    assert response.status_code == 200
    return {
        item["name"].removeprefix(f"{SEARCH} "): item["verdict"]
        for item in response.json()["items"]
    }


def test_changing_limits_recomputes_available_and_verdicts(client, db, catalog):
    headers = _user(db, "m505-limits@example.com")
    _seed_budget(client, headers)

    # Initial: available = 1000, limit = 600 -> Phone (500) in_budget, Laptop (1500) stretch (after payday? No, limit=600)
    summary_before = client.get("/api/v1/me/financial-summary", headers=headers).json()
    assert Decimal(summary_before["available"]) == Decimal("1000")
    assert Decimal(summary_before["monthly_purchase_limit"]) == Decimal("600")
    assert _verdicts(client, headers) == {
        "Phone": "in_budget",
        "Laptop": "over_budget",
        "TV": "over_budget",
    }

    # Lower monthly limit to 400 -> Phone (500) becomes stretch/over_budget; raise balance to 1600 and clear limit -> Laptop fits
    assert (
        client.put(
            "/api/v1/budget",
            headers=headers,
            json={
                "starting_balance": "1600",
                "payday_amount": "800",
                "payday_day": 27,
                "savings": "0",
                "monthly_purchase_limit": None,
                "max_instalment": "0",
                "payment_methods": ["card"],
            },
        ).status_code
        == 200
    )

    summary_after = client.get("/api/v1/me/financial-summary", headers=headers).json()
    assert Decimal(summary_after["available"]) == Decimal("1600")
    assert summary_after["monthly_purchase_limit"] is None
    assert _verdicts(client, headers) == {
        "Phone": "in_budget",
        "Laptop": "in_budget",
        "TV": "over_budget",
    }


def test_changing_income_recomputes_remainder_and_saving_months(client, db, catalog):
    headers = _user(db, "m505-income@example.com")
    _seed_budget(client, headers)

    # Initial remainder = 1500 - 500 = 1000. TV (3000) shortfall = 2000 -> 2 months to save.
    tv_before = client.get(f"/api/v1/products/{catalog['tv'].id}", headers=headers).json()
    assert tv_before["months_to_save"] == 2

    # Raise income to 3500 -> remainder = 3000 -> shortfall 2000 -> 1 month to save.
    assert (
        client.put(
            "/api/v1/finances",
            headers=headers,
            json={
                "incomes": [{"label": "Salary", "amount": "3500"}],
                "expenses": [{"label": "Rent", "amount": "500"}],
                "instalments": [],
                "salary_day": 27,
            },
        ).status_code
        == 200
    )

    summary = client.get("/api/v1/me/financial-summary", headers=headers).json()
    assert Decimal(summary["monthly_remainder"]) == Decimal("3000")
    tv_after = client.get(f"/api/v1/products/{catalog['tv'].id}", headers=headers).json()
    assert tv_after["months_to_save"] == 1


def test_changing_savings_below_zero_available_forces_all_over_budget(client, db, catalog):
    headers = _user(db, "m505-negative@example.com")
    _seed_budget(client, headers)

    # Set savings = 1200 with starting_balance = 1000, payday_amount = 800 -> available = -200
    assert (
        client.put(
            "/api/v1/budget",
            headers=headers,
            json={
                "starting_balance": "1000",
                "payday_amount": "800",
                "payday_day": 27,
                "savings": "1200",
                "monthly_purchase_limit": "600",
                "max_instalment": "0",
                "payment_methods": ["card"],
            },
        ).status_code
        == 200
    )

    summary = client.get("/api/v1/me/financial-summary", headers=headers).json()
    assert Decimal(summary["available"]) == Decimal("-200")
    assert summary["negative_available_warning"] is True
    assert _verdicts(client, headers) == {
        "Phone": "over_budget",
        "Laptop": "over_budget",
        "TV": "over_budget",
    }
