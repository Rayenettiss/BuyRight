"""GET /products and GET /products/{id} (M5-04).

The test database may already hold the seeded catalog, so every list call is
narrowed with SEARCH (a name no real product has).

The list is personal: only products of the user's categories (picked or from
a wanted product) with an offer in the user's shops. ``_user`` picks every
category and shop by default; the scope tests pick their own.

Budget used: wallet 1000 DT, no savings, 800 DT income (the next salary), no limit.
  - "Phone"  500 DT  → in budget
  - "Laptop" 1500 DT → stretch (passes after payday: 1000 + 800)
  - "TV"     5000 DT → over budget
"""

from decimal import Decimal

import pytest
from sqlalchemy import insert, select

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, WantedProduct, user_shops
from app.models.user import User

URL = "/api/v1/products"
SEARCH = "ZZM504"


def _pick(db, user: User, categories: list[Category], shops: list[Shop]) -> None:
    user.categories.extend(categories)
    for shop in shops:
        db.execute(insert(user_shops).values(user_id=user.id, shop_id=shop.id))
    db.flush()


def _user(
    db,
    email: str,
    *,
    budget: bool = True,
    income: str = "800",
    categories: list[Category] | None = None,
    shops: list[Shop] | None = None,
) -> dict[str, str]:
    """A user who picked *categories* and *shops* (default: every one that exists)."""
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    _pick(
        db,
        user,
        list(db.scalars(select(Category))) if categories is None else categories,
        list(db.scalars(select(Shop))) if shops is None else shops,
    )
    if budget:
        # Verdicts need the money screen too: one income line. The next salary is the
        # monthly remainder (rule 1), 800 DT here with no expenses.
        db.add(Income(user_id=user.id, label="Salary", amount=Decimal(income)))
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
        item = Product(
            catalog_key=f"m504-{key}",
            name=f"{SEARCH} {name}",
            brand="Acme",
            category_id=category.id,
            image_url=f"https://img.test/{key}.jpg",
        )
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
    assert body["items"][1]["image_url"] == "https://img.test/laptop.jpg"
    # need 100 (the user picked Phones), payment 100, value 100 (cheapest of 2 phones),
    # budget 75
    assert phone["score"] == 94
    assert phone["score_breakdown"] == {
        "need_match": 100,
        "payment_fit": 100,
        "value_for_price": 100,
        "budget_fit": 75,
    }
    assert [r["code"] for r in phone["reasons"]] == [
        "within_budget",
        "matches_category",
        "cheapest_in_category",
    ]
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
    assert phone["score"] == 94  # the user picked the Phones category


def test_detail_over_budget_estimates_saving_time(client, db, catalog):
    headers = _user(db, "m504-detail-over@example.com", income="0")

    body = client.get(f"{URL}/{catalog['tv'].id}", headers=headers).json()

    assert body["verdict"] == "over_budget"
    # No income saved for this user, so the monthly remainder is 0: saving is impossible.
    assert body["months_to_save"] is None


def test_detail_not_found(client, db):
    headers = _user(db, "m504-missing@example.com")

    response = client.get(f"{URL}/999999", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "PRODUCT_NOT_FOUND"


# ---------- Scope: only what the user picked ----------


def test_a_new_account_sees_no_products_of_the_shared_catalog(client, db, catalog):
    headers = _user(db, "m504-new@example.com", categories=[], shops=[])

    response = _get(client, headers)

    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert response.json()["items"] == []


def test_list_keeps_only_the_users_categories_and_shops(client, db, catalog):
    headers = _user(
        db, "m504-scope@example.com", categories=[catalog["phones"]], shops=[catalog["shop_a"]]
    )

    response = _get(client, headers)

    assert _names(response) == ["Phone", "Laptop"]  # the TV is a screen sold by shop B


def test_categories_without_shops_or_shops_without_categories_list_nothing(client, db, catalog):
    no_shops = _user(db, "m504-noshop@example.com", categories=[catalog["phones"]], shops=[])
    no_categories = _user(db, "m504-nocat@example.com", categories=[], shops=[catalog["shop_a"]])

    assert _get(client, no_shops).json()["total"] == 0
    assert _get(client, no_categories).json()["total"] == 0


def test_only_offers_from_the_users_shops_count(client, db, catalog):
    # Shop B's phone offer is unavailable and shop B sells no laptop.
    headers = _user(
        db, "m504-shopb@example.com", categories=[catalog["phones"]], shops=[catalog["shop_b"]]
    )

    assert _get(client, headers).json()["total"] == 0


def test_a_wanted_products_category_is_in_scope(client, db, catalog):
    headers = _user(db, "m504-wanted@example.com", categories=[], shops=[catalog["shop_b"]])
    user = db.scalar(select(User).where(User.email == "m504-wanted@example.com"))
    db.add(WantedProduct(user_id=user.id, label="A big TV", category_id=catalog["screens"].id))
    db.flush()

    assert _names(_get(client, headers)) == ["TV"]


def test_another_users_picks_never_widen_my_list(client, db, catalog):
    _user(db, "m504-other@example.com")  # picks everything
    headers = _user(
        db, "m504-mine@example.com", categories=[catalog["screens"]], shops=[catalog["shop_b"]]
    )

    assert _names(_get(client, headers)) == ["TV"]


def test_filters_outside_the_scope_give_an_empty_list(client, db, catalog):
    headers = _user(
        db, "m504-outside@example.com", categories=[catalog["phones"]], shops=[catalog["shop_a"]]
    )

    assert _get(client, headers, category_id=catalog["screens"].id).json()["total"] == 0
    assert _get(client, headers, shop_id=catalog["shop_b"].id).json()["total"] == 0


# ---------- Authentication ----------


@pytest.mark.parametrize("path", ["", "/1"])
def test_products_require_authentication(client, path):
    response = client.get(f"{URL}{path}")

    assert response.status_code == 401