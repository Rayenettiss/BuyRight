"""Monthly shopping limit: a fixed amount, or a percentage of what is left each month.

In percent mode the limit follows the money (rule 1 remainder): changing an
income or an expense changes the limit and every verdict, without saving the
budget again (rule 5).
"""

from datetime import date
from decimal import Decimal

import pytest

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Category
from app.models.user import User
from app.services.financial import (
    LimitMode,
    SpendReason,
    effective_monthly_limit,
    spending_power,
)


@pytest.mark.parametrize(
    ("mode", "fixed", "percent", "remainder", "expected"),
    [
        (LimitMode.FIXED, "600", None, "820", "600"),
        (LimitMode.FIXED, None, "30", "820", None),  # fixed without amount: no limit
        (LimitMode.PERCENT, None, "30", "820", "246"),
        (LimitMode.PERCENT, "600", "30", "820", "246"),  # the typed amount is ignored
        (LimitMode.PERCENT, None, "33", "1000", "330"),
        (LimitMode.PERCENT, None, "30", "999", "299"),  # rounded down to the dinar
        (LimitMode.PERCENT, None, "30", "-100", "0"),  # nothing left: nothing to spend
        (LimitMode.PERCENT, None, "100", "820", "820"),
        (LimitMode.PERCENT, "600", None, "820", "600"),  # no percentage: the fixed amount
        (None, "600", None, "820", "600"),
    ],
)
def test_effective_monthly_limit(mode, fixed, percent, remainder, expected):
    result = effective_monthly_limit(
        mode,
        Decimal(fixed) if fixed else None,
        Decimal(percent) if percent else None,
        Decimal(remainder),
    )
    assert result == (Decimal(expected) if expected is not None else None)


BUDGET = {
    "starting_balance": "3000",
    "payday_amount": "1500",
    "payday_day": 27,
    "savings": "0",
    "max_instalment": "0",
    "payment_methods": ["card"],
}


@pytest.fixture
def user(db, client, whole_catalog_scope):
    row = User(email="limit@example.com", password_hash="x", full_name="Limit", city="Tunis")
    db.add(row)
    db.flush()
    headers = {"Authorization": f"Bearer {create_access_token(row.id)}"}
    finances = {
        "incomes": [{"label": "Salary", "amount": "1500"}],
        "expenses": [{"label": "Rent", "amount": "680"}],  # 820 left each month
    }
    assert client.put("/api/v1/finances", headers=headers, json=finances).status_code == 200
    return headers


@pytest.fixture
def product(db):
    category = Category(name="Limit Phones")
    shop = Shop(name="Limit Shop", slug="limit-shop", base_url="https://limit.test", domain="limit.test")
    db.add_all([category, shop])
    db.flush()
    item = Product(
        catalog_key="limit-phone",
        name="Limit phone",
        category_id=category.id,
        image_url="https://img.test/limit.jpg",
    )
    db.add(item)
    db.flush()
    db.add(
        ProductOffer(
            product_id=item.id,
            shop_id=shop.id,
            external_id="limit-phone",
            price=Decimal("300"),
            product_url="https://limit.test/phone",
            availability="in_stock",
        )
    )
    db.flush()
    return item


def _verdict(client, headers, product):
    return client.get(f"/api/v1/products/{product.id}", headers=headers).json()["verdict"]


def test_percent_limit_is_saved_and_returned_with_its_amount(client, user):
    body = {**BUDGET, "monthly_limit_mode": "percent", "monthly_limit_percent": "30"}

    assert client.put("/api/v1/budget", headers=user, json=body).status_code == 200
    budget = client.get("/api/v1/budget", headers=user).json()
    summary = client.get("/api/v1/me/financial-summary", headers=user).json()

    assert budget["monthly_limit_mode"] == "percent"
    assert Decimal(budget["monthly_limit_percent"]) == Decimal("30")
    assert Decimal(budget["effective_monthly_limit"]) == Decimal("246")  # 30 % of 820
    assert Decimal(summary["monthly_purchase_limit"]) == Decimal("246")
    assert summary["monthly_limit_mode"] == "percent"


def test_the_limit_and_verdicts_follow_a_change_of_income(client, user, product):
    body = {**BUDGET, "monthly_limit_mode": "percent", "monthly_limit_percent": "30"}
    client.put("/api/v1/budget", headers=user, json=body)

    assert _verdict(client, user, product) != "in_budget"  # 300 DT > 246 DT limit

    raise_ = {
        "incomes": [{"label": "Salary", "amount": "2000"}],  # 1320 left: limit 396
        "expenses": [{"label": "Rent", "amount": "680"}],
    }
    assert client.put("/api/v1/finances", headers=user, json=raise_).status_code == 200

    budget = client.get("/api/v1/budget", headers=user).json()
    assert Decimal(budget["effective_monthly_limit"]) == Decimal("396")
    assert _verdict(client, user, product) == "in_budget"


def test_fixed_limit_stays_as_typed(client, user, product):
    body = {**BUDGET, "monthly_purchase_limit": "250"}

    client.put("/api/v1/budget", headers=user, json=body)
    budget = client.get("/api/v1/budget", headers=user).json()

    assert budget["monthly_limit_mode"] == "fixed"
    assert Decimal(budget["effective_monthly_limit"]) == Decimal("250")
    assert _verdict(client, user, product) != "in_budget"


@pytest.mark.parametrize(
    "extra",
    [
        {"monthly_limit_mode": "percent"},  # no percentage
        {"monthly_limit_mode": "percent", "monthly_limit_percent": "0"},
        {"monthly_limit_mode": "percent", "monthly_limit_percent": "101"},
        {"monthly_limit_mode": "weekly"},
    ],
)
def test_invalid_limit_settings_are_refused(client, user, extra):
    response = client.put("/api/v1/budget", headers=user, json={**BUDGET, **extra})

    assert response.status_code == 422


# ── Spendable now: the header follows the same rule as the verdicts ──

DEC_8 = date(2026, 12, 8)


@pytest.mark.parametrize(
    ("available", "limit", "used", "mode", "amount", "reason", "resets"),
    [
        # limit off: the money available decides
        ("3120", None, "0", LimitMode.OFF, "3120", SpendReason.AVAILABLE, None),
        # more limit left than money: still the money, but the limit resets monthly
        ("3120", "3500", "0", LimitMode.FIXED, "3120", SpendReason.AVAILABLE, date(2027, 1, 1)),
        # less limit left than money (the screenshot case): the limit decides
        ("3120", "588", "0", LimitMode.PERCENT, "588", SpendReason.MONTHLY_LIMIT, date(2027, 1, 1)),
        ("3120", "588", "200", LimitMode.PERCENT, "388", SpendReason.MONTHLY_LIMIT, date(2027, 1, 1)),
        # limit used up this month
        ("3120", "588", "588", LimitMode.PERCENT, "0", SpendReason.LIMIT_REACHED, date(2027, 1, 1)),
        ("3120", "250", "300", LimitMode.FIXED, "0", SpendReason.LIMIT_REACHED, date(2027, 1, 1)),
        # percent limit with nothing left each month
        ("3120", "0", "0", LimitMode.PERCENT, "0", SpendReason.NO_REMAINDER, date(2027, 1, 1)),
        # rule 6: savings and instalments take all the money
        ("-50", "588", "0", LimitMode.PERCENT, "0", SpendReason.NEGATIVE_AVAILABLE, date(2027, 1, 1)),
        ("0", None, "0", LimitMode.OFF, "0", SpendReason.NEGATIVE_AVAILABLE, None),
    ],
)
def test_spending_power(available, limit, used, mode, amount, reason, resets):
    power = spending_power(
        Decimal(available), Decimal(limit) if limit else None, Decimal(used), mode, DEC_8
    )

    assert (power.amount, power.reason, power.limit_resets_on) == (Decimal(amount), reason, resets)


def test_limit_resets_in_january_after_december():
    power = spending_power(Decimal("100"), Decimal("50"), Decimal("0"), LimitMode.FIXED, DEC_8)
    assert power.limit_resets_on == date(2027, 1, 1)
    june = spending_power(Decimal("100"), Decimal("50"), Decimal("0"), LimitMode.FIXED, date(2026, 6, 30))
    assert june.limit_resets_on == date(2026, 7, 1)


def test_summary_says_what_can_be_spent_now(client, user):
    body = {**BUDGET, "monthly_limit_mode": "percent", "monthly_limit_percent": "30"}
    client.put("/api/v1/budget", headers=user, json=body)

    summary = client.get("/api/v1/me/financial-summary", headers=user).json()

    assert Decimal(summary["available"]) == Decimal("3000")
    assert Decimal(summary["spendable_now"]) == Decimal("246")  # 30 % of 820
    assert summary["spendable_reason"] == "monthly_limit"
    assert summary["limit_resets_on"] is not None


def test_switching_the_limit_off_keeps_its_settings(client, user, product):
    on = {**BUDGET, "monthly_limit_mode": "percent", "monthly_limit_percent": "30"}
    client.put("/api/v1/budget", headers=user, json=on)
    assert _verdict(client, user, product) != "in_budget"  # 300 DT > 246 DT

    off = {**BUDGET, "monthly_limit_mode": "off", "monthly_limit_percent": "30"}
    assert client.put("/api/v1/budget", headers=user, json=off).status_code == 200

    budget = client.get("/api/v1/budget", headers=user).json()
    summary = client.get("/api/v1/me/financial-summary", headers=user).json()
    assert budget["monthly_limit_mode"] == "off"
    assert Decimal(budget["monthly_limit_percent"]) == Decimal("30")  # kept for later
    assert budget["effective_monthly_limit"] is None
    assert Decimal(summary["spendable_now"]) == Decimal("3000")
    assert summary["spendable_reason"] == "available"
    assert _verdict(client, user, product) == "in_budget"


# ── The card says what blocks a product ──


def _listed(client, headers, product):
    items = client.get("/api/v1/products", headers=headers).json()["items"]
    return next(item for item in items if item["id"] == product.id)


def test_list_item_says_the_monthly_limit_blocks(client, user, product):
    client.put("/api/v1/budget", headers=user, json={**BUDGET, "monthly_purchase_limit": "200"})

    item = _listed(client, user, product)  # 300 DT > 200 DT left

    assert item["blocker"]["code"] == "monthly_limit"
    assert Decimal(item["blocker"]["amount"]) == Decimal("200")
    assert "Above your monthly limit (200 DT left)" in item["blocker"]["text"]


def test_list_item_has_no_blocker_when_it_fits(client, user, product):
    client.put("/api/v1/budget", headers=user, json={**BUDGET, "monthly_purchase_limit": "400"})

    item = _listed(client, user, product)

    assert item["verdict"] == "in_budget"
    assert item["blocker"] is None


def test_list_item_has_no_limit_blocker_when_the_limit_is_off(client, user, product):
    off = {**BUDGET, "monthly_limit_mode": "off", "monthly_purchase_limit": "200"}
    client.put("/api/v1/budget", headers=user, json=off)

    item = _listed(client, user, product)

    assert item["verdict"] == "in_budget"
    assert item["blocker"] is None
