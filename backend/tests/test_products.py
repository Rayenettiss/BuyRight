"""GET /products and GET /products/{id} (M5-04).

The test database may already hold the seeded catalog, so every list call is
narrowed with SEARCH (a name no real product has).

Budget used: wallet 1000 DT, no savings, 800 DT on payday, no limit.
  - "Phone"  500 DT  → in budget
  - "Laptop" 1500 DT → stretch (passes after payday: 1000 + 800)
  - "TV"     5000 DT → over budget
"""

from decimal import Decimal

import pytest

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income
from app.models.user import User

URL = "/api/v1/products"
SEARCH = "ZZM504"


def _user(db, email: str, *, budget: bool = True) -> dict[str, str]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    if budget:
        # Verdicts need the money screen too: one income line (0 keeps the
        # monthly remainder at 0, as the saving-time test expects).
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
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def catalog(db):
    phones = Category(name="M504 Phones")
    screens = Category(name="M504 Screens")
    shop_a = Shop(name="M504 Shop A", slug="m504-a", base_url="https://a.m504.test", domain="a.m504.test")
    shop_b = Shop(name="M504 Shop B", slug="m504-b", base_url="https://b.m504.test", domain="b.m504.test")
    closed = Shop(
        name="M504 Closed",
        slug="m504-closed",
        base_url="https://closed.m504.test",
        domain="closed.m504.test",
        is_active=False,
    )
    db.add_all([phones, screens, shop_a, shop_b, closed])
    db.flush()

    def product(key: str, name: str, category: Category) -> Product:
        item = Product(catalog_key=f"m504-{key}", name=f"{SEARCH} {name}", brand="Acme", category_id=category.id)
        db.add(item)
        db.flush()
        return item

    phone = product("phone", "Phone", phones)
    phone.image_url = "https://a.m504.test/img/phone.jpg"
    laptop = product("laptop", "Laptop", phones)
    tv = product("tv", "TV", screens)
    closed_only = product("closed", "Closed shop only", phones)
    gone = product("gone", "Sold out everywhere", phones)

    def offer(item: Product, shop: Shop, price: str, availability: str = "in_stock") -> ProductOffer:
        row = ProductOffer(
            product_id=item.id,
            shop_id=shop.id,
            external_id=f"{item.catalog_key}-{shop.slug}",
            price=Decimal(price),
            product_url=f"https://{shop.domain}/{item.catalog_key}",
            availability=availability,
        )
        db.add(row)
        return row

    offer(phone, shop_a, "500")
    offer(phone, shop_b, "450", availability="unavailable")  # cheaper but can't be bought
    offer(laptop, shop_a, "1500")
    offer(tv, shop_b, "5000")
    offer(closed_only, closed, "100")
    offer(gone, shop_a, "200", availability="unavailable")
    db.flush()

    return {
        "phones": phones,
        "screens": screens,
        "shop_a": shop_a,
        "shop_b": shop_b,
        "phone": phone,
        "laptop": laptop,
        "tv": tv,
        "gone": gone,
    }


def _names(response) -> list[str]:
    return [item["name"].removeprefix(f"{SEARCH} ") for item in response.json()["items"]]


def _get(client, headers, **params):
    return client.get(URL, headers=headers, params={"search": SEARCH, **params})


# ---------- List: verdicts and default order ----------


def test_list_ranks_by_verdict_with_cheapest_available_offer(client, db, catalog):
    headers = _user(db, "m504-list@example.com")

    response = _get(client, headers)

    assert response.status_code == 200
    body = response.json()
    assert body["has_budget"] is True
    assert body["total"] == 3  # closed-shop and sold-out products are left out
    assert _names(response) == ["Phone", "Laptop", "TV"]
    assert [item["verdict"] for item in body["items"]] == ["in_budget", "stretch", "over_budget"]

    phone = body["items"][0]
    assert Decimal(phone["price"]) == Decimal("500")  # the 450 DT offer is unavailable
    assert phone["shop"]["slug"] == "m504-a"
    assert phone["offers_count"] == 2
    assert phone["currency"] == "TND"
    assert phone["image_url"] == "https://a.m504.test/img/phone.jpg"
    assert body["items"][1]["image_url"] is None  # the laptop has no image
    # need 50 (no preferences), payment 100, value 100 (cheapest of 2 phones), budget 75
    assert phone["score"] == 81
    assert phone["score_breakdown"] == {
        "need_match": 50,
        "payment_fit": 100,
        "value_for_price": 100,
        "budget_fit": 75,
    }
    assert [r["code"] for r in phone["reasons"]] == ["within_budget", "cheapest_in_category"]
    assert "500" in phone["reason"]


def test_list_without_budget_has_no_verdicts(client, db, catalog):
    headers = _user(db, "m504-nobudget@example.com", budget=False)

    response = _get(client, headers)

    assert response.json()["has_budget"] is False
    assert {item["verdict"] for item in response.json()["items"]} == {None}
    assert _get(client, headers, verdict="in_budget").json()["total"] == 0


# ---------- Filters ----------


def test_filter_by_category(client, db, catalog):
    headers = _user(db, "m504-category@example.com")

    response = _get(client, headers, category_id=catalog["screens"].id)

    assert _names(response) == ["TV"]


@pytest.mark.parametrize(
    ("verdicts", "expected"),
    [
        (["in_budget"], ["Phone"]),
        (["stretch"], ["Laptop"]),
        (["in_budget", "stretch"], ["Phone", "Laptop"]),
        (["over_budget"], ["TV"]),
    ],
)
def test_filter_by_verdict(client, db, catalog, verdicts, expected):
    headers = _user(db, f"m504-verdict-{'-'.join(verdicts)}@example.com")

    response = _get(client, headers, verdict=verdicts)

    assert response.status_code == 200
    assert _names(response) == expected
    assert response.json()["total"] == len(expected)


def test_filter_by_shop_uses_that_shops_offer(client, db, catalog):
    headers = _user(db, "m504-shop@example.com")

    response = _get(client, headers, shop_id=catalog["shop_b"].id)

    # Shop B's phone offer is unavailable, so only its TV is listed.
    assert _names(response) == ["TV"]
    assert response.json()["items"][0]["shop"]["slug"] == "m504-b"


def test_filters_combine(client, db, catalog):
    headers = _user(db, "m504-combine@example.com")

    response = _get(client, headers, category_id=catalog["phones"].id, verdict="stretch")

    assert _names(response) == ["Laptop"]


# ---------- Sorting and paging ----------


@pytest.mark.parametrize(
    ("sort", "expected"),
    [
        ("verdict", ["Phone", "Laptop", "TV"]),
        ("price_asc", ["Phone", "Laptop", "TV"]),
        ("price_desc", ["TV", "Laptop", "Phone"]),
        ("score", ["Phone", "Laptop", "TV"]),  # scores 81, 31, 25
    ],
)
def test_sort(client, db, catalog, sort, expected):
    headers = _user(db, f"m504-sort-{sort}@example.com")

    response = _get(client, headers, sort=sort)

    assert response.status_code == 200
    assert _names(response) == expected


def test_paging_after_filtering_and_sorting(client, db, catalog):
    headers = _user(db, "m504-paging@example.com")

    response = _get(client, headers, sort="price_desc", page=2, page_size=2)

    body = response.json()
    assert body["total"] == 3
    assert (body["page"], body["page_size"]) == (2, 2)
    assert _names(response) == ["Phone"]


@pytest.mark.parametrize(
    "params",
    [{"verdict": "cheap"}, {"sort": "name"}, {"page": 0}, {"page_size": 101}, {"category_id": 0}],
)
def test_invalid_parameters(client, db, params):
    headers = _user(db, f"m504-invalid-{next(iter(params))}@example.com")

    response = client.get(URL, headers=headers, params=params)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


# ---------- Detail ----------


def test_detail_has_verdict_best_offer_and_all_offers(client, db, catalog):
    headers = _user(db, "m504-detail@example.com")

    response = client.get(f"{URL}/{catalog['laptop'].id}", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "stretch"
    assert body["cash_allowed"] is False  # 1500 DT > 1000 DT available
    assert Decimal(body["best_offer"]["price"]) == Decimal("1500")
    assert body["has_budget"] is True


def test_detail_lists_unavailable_offers_but_ignores_them(client, db, catalog):
    headers = _user(db, "m504-detail-offers@example.com")

    phone = client.get(f"{URL}/{catalog['phone'].id}", headers=headers).json()
    gone = client.get(f"{URL}/{catalog['gone'].id}", headers=headers).json()

    assert len(phone["offers"]) == 2
    assert phone["image_url"] == "https://a.m504.test/img/phone.jpg"
    assert Decimal(phone["best_offer"]["price"]) == Decimal("500")
    assert phone["best_offer"]["currency"] == "TND"
    assert phone["verdict"] == "in_budget"
    assert gone["best_offer"] is None
    assert gone["verdict"] is None
    assert (gone["score"], gone["score_breakdown"], gone["reasons"]) == (None, None, [])
    assert phone["score"] == 81


def test_detail_over_budget_estimates_saving_time(client, db, catalog):
    headers = _user(db, "m504-detail-over@example.com")

    body = client.get(f"{URL}/{catalog['tv'].id}", headers=headers).json()

    assert body["verdict"] == "over_budget"
    # No income saved for this user, so the monthly remainder is 0: saving is impossible.
    assert body["months_to_save"] is None


def test_detail_not_found(client, db):
    headers = _user(db, "m504-missing@example.com")

    response = client.get(f"{URL}/999999", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


# ---------- Authentication ----------


@pytest.mark.parametrize("path", ["", "/1"])
def test_products_require_authentication(client, path):
    response = client.get(f"{URL}{path}")

    assert response.status_code == 401