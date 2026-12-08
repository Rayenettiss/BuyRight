"""Recommendation score, breakdown and reasons on GET /products (M5-03).

Real Postgres, Qdrant in memory and the deterministic FakeEmbedder. The test
transaction deletes the seeded catalog, so the scored set is exactly the
products built here (and rolled back at the end).

Money of the users: wallet 1000 DT, 800 DT on payday, no limit.

  - iPhone        Phones  900 DT (Shop A) / 850 DT (Shop B)  → in budget
  - Cheap TV      TVs     600 DT (Shop B)                    → in budget
  - Pricey phone  Phones 2500 DT (Shop A)                    → over budget
  - Sold out      Phones  unavailable everywhere             → not listed
  - Closed shop   Phones  100 DT in an inactive shop         → not listed
"""

from decimal import Decimal

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import delete

from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, WantedProduct
from app.models.user import User
from app.services.embedder import FakeEmbedder
from app.services.indexer import chunks_of, index_catalog


@pytest.fixture(autouse=True)
def _whole_catalog(whole_catalog_scope: None) -> None:
    """These tests are not about the user's scope (see conftest)."""


URL = "/api/v1/products"


@pytest.fixture(autouse=True)
def _empty_catalog(db):
    db.execute(delete(Product))
    db.flush()


@pytest.fixture
def embedder():
    return FakeEmbedder()


@pytest.fixture
def qdrant():
    client = QdrantClient(":memory:")
    yield client
    client.close()


@pytest.fixture
def catalog(db, qdrant, embedder):
    phones = Category(name="M503 Phones")
    tvs = Category(name="M503 TVs")
    shop_a = Shop(name="M503 A", slug="m503-a", base_url="https://a.m503.test", domain="a.m503.test")
    shop_b = Shop(name="M503 B", slug="m503-b", base_url="https://b.m503.test", domain="b.m503.test")
    closed = Shop(
        name="M503 Closed",
        slug="m503-closed",
        base_url="https://c.m503.test",
        domain="c.m503.test",
        is_active=False,
    )
    db.add_all([phones, tvs, shop_a, shop_b, closed])
    db.flush()

    def product(key: str, name: str, category: Category) -> Product:
        item = Product(
            catalog_key=f"m503-{key}",
            name=name,
            brand="Acme",
            category_id=category.id,
            description=f"{name} by Acme.",
            image_url=f"https://img.test/{key}.jpg",
        )
        db.add(item)
        db.flush()
        return item

    def offer(item: Product, shop: Shop, price: str, availability: str = "in_stock") -> None:
        db.add(
            ProductOffer(
                product_id=item.id,
                shop_id=shop.id,
                external_id=f"{item.catalog_key}-{shop.slug}",
                price=Decimal(price),
                product_url=f"https://{shop.domain}/{item.catalog_key}",
                availability=availability,
            )
        )

    iphone = product("iphone", "Aurora X1 smartphone", phones)
    tv = product("tv", "Zenith 40 television", tvs)
    pricey = product("pricey", "Titan Pro smartphone", phones)
    sold_out = product("soldout", "Ghost S0 smartphone", phones)
    closed_only = product("closed", "Shadow C1 smartphone", phones)
    offer(iphone, shop_a, "900")
    offer(iphone, shop_b, "850")
    offer(tv, shop_b, "600")
    offer(pricey, shop_a, "2500")
    offer(sold_out, shop_a, "300", availability="unavailable")
    offer(closed_only, closed, "100")
    db.flush()

    index_catalog(db, qdrant, embedder)

    app.dependency_overrides[get_optional_qdrant] = lambda: qdrant
    app.dependency_overrides[get_embedder] = lambda: embedder
    yield {
        "phones": phones,
        "tvs": tvs,
        "shop_a": shop_a,
        "iphone": iphone,
        "tv": tv,
        "pricey": pricey,
        "sold_out": sold_out,
    }
    app.dependency_overrides.pop(get_optional_qdrant, None)
    app.dependency_overrides.pop(get_embedder, None)


def _user(db, email: str, *, budget: bool = True) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    if budget:
        db.add(Income(user_id=user.id, label="Salary", amount=Decimal("800")))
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


def _wants_the_iphone(db, user, catalog) -> None:
    """A wanted product whose label is the iPhone's identity chunk: FakeEmbedder
    gives the same vector, so the similarity is exactly 1."""
    db.add(
        WantedProduct(
            user_id=user.id,
            category_id=catalog["phones"].id,
            label=chunks_of(catalog["iphone"])[0].text,
            price_min=Decimal("800"),
            price_max=Decimal("1000"),
        )
    )
    db.flush()


def _by_name(response) -> dict[str, dict]:
    return {item["name"]: item for item in response.json()["items"]}


def _codes(item) -> list[str]:
    return [r["code"] for r in item["reasons"]]


# ---------- Preferences drive need_match and reasons ----------


def test_wanted_product_gets_the_highest_need_match_and_a_matches_wanted_reason(
    client, db, catalog
):
    user, headers = _user(db, "m503-wanted@example.com")
    _wants_the_iphone(db, user, catalog)

    items = _by_name(client.get(URL, headers=headers))

    iphone = items["Aurora X1 smartphone"]
    assert iphone["score_breakdown"]["need_match"] == 100
    assert all(
        other["score_breakdown"]["need_match"] < 100
        for name, other in items.items()
        if name != "Aurora X1 smartphone"
    )
    assert _codes(iphone) == ["within_budget", "matches_wanted", "in_price_range"]
    assert iphone["reasons"][1]["text"] == (
        f'Close to your wanted product "{chunks_of(catalog["iphone"])[0].text}"'
    )
    assert "matches_wanted" not in _codes(items["Zenith 40 television"])


def test_a_better_score_comes_first_inside_a_verdict_tier(client, db, catalog):
    user, headers = _user(db, "m503-order@example.com")
    _wants_the_iphone(db, user, catalog)

    verdict_order = client.get(URL, headers=headers).json()["items"]
    price_order = client.get(URL, headers=headers, params={"sort": "price_asc"}).json()["items"]

    # Both are in budget; the TV is cheaper but the iPhone fits the user better.
    assert [i["verdict"] for i in verdict_order[:2]] == ["in_budget", "in_budget"]
    assert [i["name"] for i in price_order[:2]][0] == "Zenith 40 television"
    assert [i["name"] for i in verdict_order[:2]] == [
        "Aurora X1 smartphone",
        "Zenith 40 television",
    ]
    assert verdict_order[0]["score"] > verdict_order[1]["score"]
    assert verdict_order[2]["verdict"] == "over_budget"  # a higher tier never loses to score


def test_sort_by_score_is_descending(client, db, catalog):
    user, headers = _user(db, "m503-sortscore@example.com")
    _wants_the_iphone(db, user, catalog)

    items = client.get(URL, headers=headers, params={"sort": "score"}).json()["items"]

    scores = [item["score"] for item in items]
    assert scores == sorted(scores, reverse=True)
    assert len(scores) == 3


def test_category_interest_gives_a_reason(client, db, catalog):
    user, headers = _user(db, "m503-category@example.com")
    user.categories.append(catalog["tvs"])
    db.flush()

    items = _by_name(client.get(URL, headers=headers))

    tv = items["Zenith 40 television"]
    assert tv["score_breakdown"]["need_match"] == 100
    assert "matches_category" in _codes(tv)
    assert items["Zenith 40 television"]["reasons"][-1]["text"] == "Matches your interest in M503 TVs"
    assert items["Aurora X1 smartphone"]["score_breakdown"]["need_match"] == 0


# ---------- Unavailable products ----------


def test_unavailable_only_product_is_not_listed_and_has_no_score_in_detail(client, db, catalog):
    _, headers = _user(db, "m503-gone@example.com")

    names = set(_by_name(client.get(URL, headers=headers)))
    detail = client.get(f"{URL}/{catalog['sold_out'].id}", headers=headers)

    assert "Ghost S0 smartphone" not in names
    assert "Shadow C1 smartphone" not in names  # inactive shop only
    assert detail.status_code == 200
    body = detail.json()
    assert body["score"] is None
    assert body["score_breakdown"] is None
    assert body["reasons"] == []


# ---------- Degraded modes ----------


def test_without_an_embedder_scores_still_exist_without_the_semantic_part(client, db, catalog):
    user, headers = _user(db, "m503-noembedder@example.com")
    _wants_the_iphone(db, user, catalog)
    app.dependency_overrides[get_embedder] = lambda: None

    response = client.get(URL, headers=headers)

    assert response.status_code == 200
    items = _by_name(response)
    iphone = items["Aurora X1 smartphone"]
    assert isinstance(iphone["score"], int)
    # cat (0.3) and range (0.2) only: both match for the iPhone
    assert iphone["score_breakdown"]["need_match"] == 100
    assert "matches_wanted" not in _codes(iphone)
    assert all(isinstance(item["score"], int) for item in items.values())


def test_a_qdrant_failure_does_not_break_the_list(client, db, catalog):
    user, headers = _user(db, "m503-qdrantdown@example.com")
    _wants_the_iphone(db, user, catalog)
    app.dependency_overrides[get_optional_qdrant] = lambda: QdrantClient(":memory:")  # no collection

    response = client.get(URL, headers=headers)

    assert response.status_code == 200
    assert isinstance(_by_name(response)["Aurora X1 smartphone"]["score"], int)


# ---------- Isolation and consistency ----------


def test_another_users_preferences_never_change_my_scores(client, db, catalog):
    _, headers_a = _user(db, "m503-a@example.com")
    before = client.get(URL, headers=headers_a).json()

    user_b, headers_b = _user(db, "m503-b@example.com")
    _wants_the_iphone(db, user_b, catalog)
    user_b.categories.append(catalog["tvs"])
    db.flush()
    scores_b = client.get(URL, headers=headers_b).json()
    after = client.get(URL, headers=headers_a).json()

    assert after == before
    assert [i["score"] for i in scores_b["items"]] != [i["score"] for i in before["items"]]


def test_a_product_has_the_same_score_in_every_list_and_in_its_detail(client, db, catalog):
    user, headers = _user(db, "m503-consistent@example.com")
    _wants_the_iphone(db, user, catalog)
    iphone_id = catalog["iphone"].id

    def from_list(**params):
        items = client.get(URL, headers=headers, params=params).json()["items"]
        return next(i for i in items if i["id"] == iphone_id)

    everything = from_list()
    by_category = from_list(category_id=catalog["phones"].id)
    by_shop = from_list(shop_id=catalog["shop_a"].id)  # shop A sells it at 900, not 850
    by_verdict = from_list(verdict="in_budget")
    detail = client.get(f"{URL}/{iphone_id}", headers=headers).json()

    assert Decimal(by_shop["price"]) == Decimal("900")
    assert Decimal(everything["price"]) == Decimal("850")
    for other in (by_category, by_shop, by_verdict, detail):
        assert other["score"] == everything["score"]
        assert other["score_breakdown"] == everything["score_breakdown"]
        assert other["reasons"] == everything["reasons"]


# ---------- Rule 20 ----------


def test_without_a_budget_payment_and_budget_fit_are_null(client, db, catalog):
    _, headers = _user(db, "m503-nobudget@example.com", budget=False)

    items = _by_name(client.get(URL, headers=headers))
    detail = client.get(f"{URL}/{catalog['iphone'].id}", headers=headers).json()

    assert len(items) == 3
    for item in items.values():
        breakdown = item["score_breakdown"]
        assert breakdown["payment_fit"] is None
        assert breakdown["budget_fit"] is None
        assert item["verdict"] is None
        # mean of the two criteria that apply, half up
        expected = (breakdown["need_match"] + breakdown["value_for_price"] + 1) // 2
        assert item["score"] == expected
    assert detail["score_breakdown"]["payment_fit"] is None
    assert detail["score"] == items["Aurora X1 smartphone"]["score"]
