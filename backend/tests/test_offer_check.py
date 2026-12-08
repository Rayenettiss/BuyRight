"""Complete products only, "Go to shop" page check and stale prices (M7-04).

No network: the adapter is driven by httpx.MockTransport, and the service and
endpoints get a fake page checker.

Money of the user: wallet 1000 DT, 800 DT on payday, no limit.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import insert

from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Budget, Category, Income, user_shops
from app.models.user import User
from app.routers.offers import get_offer_checker
from app.services import offer_check
from scripts.adapters.base import CatalogOffer, CatalogProduct
from scripts.adapters.web_catalog import PageCheck, WebCatalogAdapter

SEARCH = "ZZCHECK"
NOW = datetime.now(UTC)
FRESH = NOW - timedelta(hours=1)
OLD = NOW - timedelta(days=3)


# ---------- Adapter: one page ----------


def _page(price="499.000"):
    return f"""<html><head><script type="application/ld+json">{{
      "@type":"Product","name":"Acme Phone","sku":"P1",
      "offers":{{"@type":"Offer","price":"{price}","priceCurrency":"TND",
      "availability":"https://schema.org/InStock"}}}}</script>
      <meta property="og:image" content="/img/p1.jpg"></head><body></body></html>"""


def _adapter(routes: dict[str, httpx.Response]) -> WebCatalogAdapter:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
        return routes.get(request.url.path, httpx.Response(404))

    return WebCatalogAdapter(
        shop_slug="acme",
        base_url="https://acme.test",
        transport=httpx.MockTransport(handler),
        delay_seconds=0,
    )


@pytest.mark.parametrize(
    ("path", "response", "status"),
    [
        ("/p1", httpx.Response(200, text=_page()), "ok"),
        ("/gone", httpx.Response(404), "gone"),
        ("/removed", httpx.Response(410), "gone"),
        ("/moved", httpx.Response(302, headers={"location": "/"}), "gone"),
        ("/private/p", httpx.Response(200, text=_page()), "blocked"),
        ("/refused", httpx.Response(403), "blocked"),
        ("/broken", httpx.Response(500), "error"),
    ],
)
def test_check_page_statuses(path, response, status):
    routes = {path: response, "/": httpx.Response(200, text="<html><h1>Home</h1></html>")}
    with _adapter(routes) as adapter:
        result = adapter.check_page(f"https://acme.test{path}")

    assert result.status == status


def test_check_page_reads_the_current_price():
    with _adapter({"/p1": httpx.Response(200, text=_page("549.000"))}) as adapter:
        result = adapter.check_page("https://acme.test/p1")

    assert result.offer is not None
    assert result.offer.price == Decimal("549.000")
    assert result.product.image_url == "https://acme.test/img/p1.jpg"


# ---------- Fake checker for the service and the endpoints ----------


class FakeChecker:
    """Answers check_page with a fixed PageCheck and counts the calls."""

    def __init__(self, result: PageCheck):
        self.result = result
        self.calls: list[str] = []

    def __call__(self, shop: Shop) -> "FakeChecker":
        return self

    def __enter__(self) -> "FakeChecker":
        return self

    def __exit__(self, *_exc) -> None:
        return None

    def check_page(self, url: str) -> PageCheck:
        self.calls.append(url)
        return self.result

    def robots_state(self):
        return None, 0.0

    def use_robots(self, robots, crawl_delay) -> None:
        return None


def _ok(price: str) -> PageCheck:
    product = CatalogProduct("p", "Acme Phone", "Acme", None, "Phones", None, "https://img.test/new.jpg")
    offer = CatalogOffer("p", "check-a", "P1", Decimal(price), "https://a.check.test/p1", "in_stock")
    return PageCheck("ok", product=product, offer=offer)


GONE = PageCheck("gone", detail="HTTP 404")


@pytest.fixture(autouse=True)
def _fresh_politeness():
    offer_check.reset_politeness()
    yield
    offer_check.reset_politeness()


@pytest.fixture
def catalog(db):
    phones = Category(name="Check Phones")
    shop_a = Shop(name="Check A", slug="check-a", base_url="https://a.check.test", domain="a.check.test")
    shop_b = Shop(name="Check B", slug="check-b", base_url="https://b.check.test", domain="b.check.test")
    db.add_all([phones, shop_a, shop_b])
    db.flush()

    def product(key: str, image: str | None = "https://img.test/x.jpg") -> Product:
        item = Product(
            catalog_key=f"check-{key}", name=f"{SEARCH} {key}", category_id=phones.id, image_url=image
        )
        db.add(item)
        db.flush()
        return item

    def offer(item, shop, price, *, url=None, external=None, checked=FRESH, availability="in_stock"):
        row = ProductOffer(
            product_id=item.id,
            shop_id=shop.id,
            external_id=external or f"{item.catalog_key}-{shop.slug}",
            price=Decimal(price),
            product_url=url if url is not None else f"https://{shop.domain}/{item.catalog_key}",
            availability=availability,
            last_checked_at=checked,
        )
        db.add(row)
        db.flush()
        return row

    return {"phones": phones, "shop_a": shop_a, "shop_b": shop_b, "product": product, "offer": offer}


def _user(db, catalog) -> dict[str, str]:
    user = User(email="check@example.com", password_hash="test-password-hash")
    db.add(user)
    db.flush()
    user.categories.append(catalog["phones"])
    for shop in (catalog["shop_a"], catalog["shop_b"]):
        db.execute(insert(user_shops).values(user_id=user.id, shop_id=shop.id))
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


def _names(client, headers) -> list[str]:
    response = client.get("/api/v1/products", headers=headers, params={"search": SEARCH})
    return [item["name"].removeprefix(f"{SEARCH} ") for item in response.json()["items"]]


def _use_checker(checker) -> None:
    app.dependency_overrides[get_offer_checker] = lambda: checker


# ---------- Complete products only ----------


def test_incomplete_products_and_unusable_offers_are_not_listed(client, db, catalog):
    product, offer, a = catalog["product"], catalog["offer"], catalog["shop_a"]
    offer(product("complete"), a, "300")
    offer(product("no-image", image=None), a, "300")
    offer(product("blank-image", image="  "), a, "300")
    offer(product("free"), a, "0")
    offer(product("no-link"), a, "300", url="")
    offer(product("relative-link"), a, "300", url="/p/relative")
    offer(product("demo"), a, "300", external="demo:phone")
    headers = _user(db, catalog)

    assert _names(client, headers) == ["complete"]


def test_a_demo_offer_never_wins_over_a_real_one(client, db, catalog):
    item = catalog["product"]("mixed")
    catalog["offer"](item, catalog["shop_a"], "100", external="demo:mixed")
    catalog["offer"](item, catalog["shop_b"], "300")
    headers = _user(db, catalog)

    listed = client.get("/api/v1/products", headers=headers, params={"search": SEARCH}).json()

    assert Decimal(listed["items"][0]["price"]) == Decimal("300")


# ---------- Service ----------


def test_a_gone_page_marks_the_offer_unavailable(db, catalog):
    row = catalog["offer"](catalog["product"]("gone"), catalog["shop_a"], "300")

    result = offer_check.check_offer(db, row, factory=FakeChecker(GONE))

    assert result.status is offer_check.CheckStatus.GONE
    assert row.availability == "unavailable"


def test_a_page_that_answers_refreshes_price_and_time(db, catalog):
    row = catalog["offer"](catalog["product"]("ok", image=None), catalog["shop_a"], "300", checked=OLD)

    result = offer_check.check_offer(db, row, factory=FakeChecker(_ok("320")), now=NOW)

    assert result.status is offer_check.CheckStatus.OK
    assert row.price == Decimal("320")
    assert row.last_checked_at == NOW
    assert row.product.image_url == "https://img.test/new.jpg"  # filled when missing


def test_a_demo_offer_is_gone_without_asking_the_shop(db, catalog):
    row = catalog["offer"](catalog["product"]("demo"), catalog["shop_a"], "300", external="demo:x")
    checker = FakeChecker(_ok("1"))

    result = offer_check.check_offer(db, row, factory=checker)

    assert result.status is offer_check.CheckStatus.GONE
    assert checker.calls == []


@pytest.mark.parametrize("page", [PageCheck("blocked"), PageCheck("error")])
def test_blocked_or_failed_checks_leave_the_offer_alone(db, catalog, page):
    row = catalog["offer"](catalog["product"]("blocked"), catalog["shop_a"], "300", checked=OLD)

    result = offer_check.check_offer(db, row, factory=FakeChecker(page))

    assert result.status is offer_check.CheckStatus.UNCHECKED
    assert (row.price, row.availability, row.last_checked_at) == (Decimal("300"), "in_stock", OLD)


def test_a_shop_without_adapter_is_unchecked(db, catalog):
    row = catalog["offer"](catalog["product"]("none"), catalog["shop_a"], "300")

    assert offer_check.check_offer(db, row, factory=lambda shop: None).status == "unchecked"


@pytest.mark.parametrize(
    ("checked", "stale"),
    [(None, True), (NOW - timedelta(hours=25), True), (NOW - timedelta(hours=23), False)],
)
def test_is_stale_after_24_hours(db, catalog, checked, stale):
    row = catalog["offer"](catalog["product"]("age"), catalog["shop_a"], "300", checked=checked)

    assert offer_check.is_stale(row, NOW) is stale


# ---------- POST /offers/{id}/check ----------


def test_check_endpoint_reports_gone_and_the_product_leaves_the_list(client, db, catalog):
    row = catalog["offer"](catalog["product"]("leaving"), catalog["shop_a"], "300")
    headers = _user(db, catalog)
    _use_checker(FakeChecker(GONE))

    response = client.post(f"/api/v1/offers/{row.id}/check", headers=headers)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "gone"
    assert body["availability"] == "unavailable"
    assert _names(client, headers) == []


def test_check_endpoint_ok_returns_the_link_and_new_price(client, db, catalog):
    row = catalog["offer"](catalog["product"]("staying"), catalog["shop_a"], "300")
    headers = _user(db, catalog)
    _use_checker(FakeChecker(_ok("310")))

    body = client.post(f"/api/v1/offers/{row.id}/check", headers=headers).json()

    assert body["status"] == "ok"
    assert body["product_url"] == row.product_url
    assert Decimal(body["price"]) == Decimal("310")


def test_check_endpoint_needs_login_and_a_real_offer(client, db, catalog):
    headers = _user(db, catalog)

    assert client.post("/api/v1/offers/1/check").status_code == 401
    missing = client.post("/api/v1/offers/999999/check", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "OFFER_NOT_FOUND"


# ---------- M7-04: stale prices on the product page ----------


def test_a_stale_fitting_price_is_checked_before_the_verdict(client, db, catalog):
    item = catalog["product"]("stale")
    catalog["offer"](item, catalog["shop_a"], "300", checked=OLD)
    headers = _user(db, catalog)
    checker = FakeChecker(_ok("2500"))  # the price went up: no longer fits
    _use_checker(checker)

    detail = client.get(f"/api/v1/products/{item.id}", headers=headers).json()

    assert len(checker.calls) == 1
    assert Decimal(detail["best_offer"]["price"]) == Decimal("2500")
    assert detail["verdict"] == "over_budget"
    assert detail["price_stale"] is False


def test_a_fresh_price_or_a_non_fitting_verdict_is_not_checked(client, db, catalog):
    fresh = catalog["product"]("fresh")
    catalog["offer"](fresh, catalog["shop_a"], "300", checked=FRESH)
    over = catalog["product"]("over")
    catalog["offer"](over, catalog["shop_a"], "5000", checked=OLD)
    headers = _user(db, catalog)
    checker = FakeChecker(_ok("1"))
    _use_checker(checker)

    client.get(f"/api/v1/products/{fresh.id}", headers=headers)
    over_detail = client.get(f"/api/v1/products/{over.id}", headers=headers).json()

    assert checker.calls == []
    assert over_detail["price_stale"] is True


def test_a_gone_best_offer_falls_back_to_the_next_one(client, db, catalog):
    item = catalog["product"]("fallback")
    catalog["offer"](item, catalog["shop_a"], "300", checked=OLD)
    catalog["offer"](item, catalog["shop_b"], "400", checked=FRESH)
    headers = _user(db, catalog)
    _use_checker(FakeChecker(GONE))

    detail = client.get(f"/api/v1/products/{item.id}", headers=headers).json()

    assert Decimal(detail["best_offer"]["price"]) == Decimal("400")
    assert detail["best_offer"]["shop"]["slug"] == "check-b"
    assert detail["verdict"] == "in_budget"


def test_an_unchecked_stale_price_keeps_its_flag(client, db, catalog):
    item = catalog["product"]("unchecked")
    catalog["offer"](item, catalog["shop_a"], "300", checked=OLD)
    headers = _user(db, catalog)

    detail = client.get(f"/api/v1/products/{item.id}", headers=headers).json()
    listed = client.get("/api/v1/products", headers=headers, params={"search": SEARCH}).json()

    assert detail["price_stale"] is True
    assert listed["items"][0]["price_stale"] is True
