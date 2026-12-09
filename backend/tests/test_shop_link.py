"""POST /api/v1/me/shops/link (M6-03): validation, known shops, bounded trial read.

No real DNS or HTTP: the checker gets a fake resolver and a MockTransport site.
"""

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.safe_http import HostNotFoundError
from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.enums import ShopReader
from app.models.profile import Category, user_shops
from app.models.user import User
from app.routers.setup import get_shop_link_checker
from app.services import shop_link
from tests.fake_shop_site import PUBLIC_IP, FakeSite

URL = "/api/v1/me/shops/link"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("scripts.adapters.web_catalog.time.sleep", lambda s: None)


@pytest.fixture
def me(db):
    user = User(email="m603@example.com", password_hash="x")
    db.add(user)
    db.flush()
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def catalog(db):
    for name in ("Accessories", "Laptops"):
        if db.scalar(select(Category).where(Category.name == name)) is None:
            db.add(Category(name=name))
    builtin = Shop(
        name="Tunisianet", slug="m603-tunisianet", base_url="https://www.tunisianet.com.tn",
        domain="www.tunisianet.com.tn",
    )
    removed = Shop(name="Mytek", slug="m603-mytek", base_url="https://mytek.tn", domain="mytek.tn", is_active=False)
    db.add_all([builtin, removed])
    db.flush()
    return {"tunisianet": builtin, "mytek": removed}


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(settings, "scan_mode", "live")


@pytest.fixture
def indexed(monkeypatch):
    calls: list[list[int]] = []
    monkeypatch.setattr(shop_link, "index_new_products", lambda ids: calls.append(list(ids)))
    return calls


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def use_site(client):
    """use_site(site, dns=...) installs the checker; returns the clock."""

    def install(site: FakeSite, dns=None, clock=None):
        clock = clock or Clock()
        answers = dns or {}

        def resolver(host):
            result = answers.get(host, [PUBLIC_IP])
            if isinstance(result, Exception):
                raise result
            return list(result)

        checker = shop_link.ShopLinkChecker(
            resolver=resolver,
            inner_transport_factory=lambda: httpx.MockTransport(site.handler),
            clock=clock,
        )
        app.dependency_overrides[get_shop_link_checker] = lambda: checker
        return clock

    yield install
    app.dependency_overrides.pop(get_shop_link_checker, None)


def _post(client, headers, url):
    return client.post(URL, json={"url": url}, headers=headers)


def _refused(response, fragment):
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "SHOP_NOT_SUPPORTED" and error["field"] == "url"
    assert error["message"].startswith("This shop is not supported: ")
    assert fragment in error["message"]


# ---------- parse_shop_link ----------


@pytest.mark.parametrize(
    "raw,url,host,domain",
    [
        ("https://www.NewShop.tn/phones?x=1#a", "https://www.newshop.tn/phones", "www.newshop.tn", "newshop.tn"),
        ("newshop.tn", "https://newshop.tn/", "newshop.tn", "newshop.tn"),
        ("HTTP://shop.tn:80/a", "http://shop.tn/a", "shop.tn", "shop.tn"),
        ("https://shop.tn:443", "https://shop.tn/", "shop.tn", "shop.tn"),
        ("https://bücher.example.tn", "https://xn--bcher-kva.example.tn/", "xn--bcher-kva.example.tn", "xn--bcher-kva.example.tn"),
        ("  https://shop.tn./x  ", "https://shop.tn/x", "shop.tn", "shop.tn"),
    ],
)
def test_parse_accepts(raw, url, host, domain):
    link = shop_link.parse_shop_link(raw)
    assert (link.url, link.host, link.domain) == (url, host, domain)


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("", "not a valid web link"),
        ("   ", "not a valid web link"),
        ("ftp://shop.tn", "only http and https"),
        ("file:///etc/passwd", "only http and https"),
        ("javascript:alert(1)", "not a valid web link"),
        ("data:text/html,hi", "not a valid web link"),
        ("https://user:pw@shop.tn", "user name or password"),
        ("https://user@shop.tn", "user name or password"),
        ("https://shop.tn:8080", "standard web ports"),
        ("http://127.0.0.1:8000", "standard web ports"),
        ("http://localhost", "private or local"),
        ("http://printer.local", "private or local"),
        ("http://intranet", "private or local"),
        ("http://foo.internal", "private or local"),
        ("http://127.0.0.1", "private or local"),
        ("http://10.0.0.5", "private or local"),
        ("http://192.168.1.1", "private or local"),
        ("http://172.16.0.1", "private or local"),
        ("http://169.254.169.254/latest/meta-data", "private or local"),
        ("http://100.64.0.1", "private or local"),
        ("http://0.0.0.0", "private or local"),
        ("http://[::1]", "private or local"),
        ("http://[fe80::1]", "private or local"),
        ("http://[fc00::1]", "private or local"),
        ("http://[::ffff:127.0.0.1]", "private or local"),
        ("http://8.8.8.8", "not an IP address"),
        ("http://2130706433", "private or local"),
        ("http://0x7f.0.0.1", "private or local"),
        ("http://127.1", "private or local"),
        ("https://", "not a valid web link"),
        ("http://a..b.tn", "not a valid web link"),
        ("https://shop.tn/" + "a" * 3000, "not a valid web link"),
    ],
)
def test_parse_refuses(raw, reason):
    with pytest.raises(shop_link.ShopLinkRefused) as caught:
        shop_link.parse_shop_link(raw)
    assert reason in caught.value.reason


def test_shop_name_from_the_domain():
    assert shop_link._shop_name("newshop.tn") == "Newshop"
    assert shop_link._shop_name("shop.maison-deco.tn") == "Maison Deco"
    assert shop_link._shop_name("shop.tn") == "Shop"


# ---------- the endpoint ----------


def test_needs_a_token(client):
    assert client.post(URL, json={"url": "https://newshop.tn"}).status_code == 401


@pytest.mark.parametrize("body", [{"url": ""}, {"url": "https://a.tn", "extra": 1}, {}])
def test_body_is_validated(client, me, body):
    assert client.post(URL, json=body, headers=me[1]).status_code == 422


def test_an_unknown_shop_is_read_and_added(client, db, me, catalog, live, use_site, indexed):
    site = FakeSite("newshop.tn", products=6)
    use_site(site)

    response = _post(client, me[1], "https://newshop.tn/laptops")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "added" and body["products_found"] == 5
    assert body["shop"]["slug"] == "newshop-tn" and body["shop"]["name"] == "Newshop"
    shop = db.scalar(select(Shop).where(Shop.domain == "newshop.tn"))
    assert shop.reader == ShopReader.WEB_CATALOG and shop.added_by_user_id == me[0].id
    assert shop.base_url == "https://newshop.tn" and shop.is_active
    assert db.scalar(select(user_shops.c.shop_id).where(user_shops.c.user_id == me[0].id)) == shop.id
    assert len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all()) == 5
    assert len(site.product_calls) <= 5
    assert len(indexed) == 1 and len(indexed[0]) == 5


def test_a_known_domain_is_only_added_with_no_network(client, db, me, catalog, live, use_site):
    site = FakeSite()
    use_site(site, dns={"tunisianet.com.tn": HostNotFoundError("never asked")})

    for url in ("https://tunisianet.com.tn/x", "https://shop.tunisianet.com.tn", "tunisianet.com.tn"):
        response = _post(client, me[1], url)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "existing"
        assert response.json()["shop"]["id"] == catalog["tunisianet"].id

    assert site.calls == []
    rows = db.execute(select(user_shops).where(user_shops.c.user_id == me[0].id)).all()
    assert len(rows) == 1


def test_a_known_inactive_shop_is_refused(client, me, catalog, live, use_site):
    use_site(FakeSite())
    _refused(_post(client, me[1], "https://www.mytek.tn"), "removed")


def test_reading_is_switched_off_but_known_shops_still_work(client, me, catalog, use_site, monkeypatch):
    monkeypatch.setattr(settings, "scan_mode", "catalog")
    site = FakeSite()
    use_site(site)
    _refused(_post(client, me[1], "https://newshop.tn"), "switched off")
    assert _post(client, me[1], "https://www.tunisianet.com.tn").json()["status"] == "existing"
    assert site.calls == []


TRIAL_CASES = [
    ("robots disallow all", dict(robots="User-agent: *\nDisallow: /\n"), "robots.txt does not allow"),
    ("robots 404", dict(robots=404), "could not read its robots.txt"),
    ("robots 403", dict(robots=403), "refused our reader"),
    ("crawl delay", dict(robots="User-agent: *\nCrawl-delay: 10\nSitemap: https://newshop.tn/sitemap.xml\n"), "wait too long"),
    ("only category urls", dict(sitemap="<urlset><url><loc>https://newshop.tn/category/x</loc></url></urlset>"), "no product pages"),
    ("empty sitemap", dict(sitemap="<urlset></urlset>"), "no product pages"),
    ("too few priced", dict(products=5, priced=2), "only 2 products"),
]


@pytest.mark.parametrize("label,options,fragment", TRIAL_CASES, ids=[c[0] for c in TRIAL_CASES])
def test_a_failed_trial_saves_nothing(client, db, me, catalog, live, use_site, indexed, label, options, fragment):
    use_site(FakeSite("newshop.tn", **options))

    _refused(_post(client, me[1], "https://newshop.tn/"), fragment)

    assert db.scalar(select(Shop).where(Shop.domain == "newshop.tn")) is None
    assert db.scalar(select(ProductOffer).where(ProductOffer.product_url.like("https://newshop.tn/%"))) is None
    assert indexed == []


def test_the_site_is_too_slow(client, me, catalog, live, use_site):
    clock = Clock()
    site = FakeSite("newshop.tn", on_request=lambda r: setattr(clock, "now", clock.now + 25))
    use_site(site, clock=clock)
    _refused(_post(client, me[1], "https://newshop.tn/"), "didn't answer in time")


def test_the_site_does_not_answer(client, me, catalog, live, use_site):
    def boom(request):
        raise httpx.ConnectError("down")

    site = FakeSite("newshop.tn", on_request=boom)
    use_site(site)
    _refused(_post(client, me[1], "https://newshop.tn/"), "robots.txt")  # robots.txt is unreachable


def test_a_site_that_fails_after_robots_didnt_answer(client, me, catalog, live, use_site):
    site = FakeSite("newshop.tn")
    site.extra["/sitemap.xml"] = httpx.Response(500)
    site.extra["/sitemap_index.xml"] = httpx.Response(500)
    site.extra["/1_index_sitemap.xml"] = httpx.Response(500)
    use_site(site)
    _refused(_post(client, me[1], "https://newshop.tn/"), "no product pages")


def test_a_host_that_resolves_to_a_private_address_is_never_contacted(client, me, catalog, live, use_site):
    site = FakeSite("evil.tn")
    use_site(site, dns={"evil.tn": ["10.0.0.1"]})
    _refused(_post(client, me[1], "https://evil.tn/"), "private or local address")
    assert site.calls == []


def test_a_name_that_does_not_exist(client, me, catalog, live, use_site):
    use_site(FakeSite(), dns={"nosuch.tn": HostNotFoundError("no")})
    _refused(_post(client, me[1], "https://nosuch.tn/"), "could not find this website")


def test_dns_rebinding_is_refused(client, me, catalog, live, use_site):
    site = FakeSite("newshop.tn")
    answers = iter([[PUBLIC_IP], ["127.0.0.1"]])
    use_site(site)
    checker = app.dependency_overrides[get_shop_link_checker]()
    checker.resolver = lambda host: next(answers)
    _refused(_post(client, me[1], "https://newshop.tn/"), "private or local address")
    assert site.calls == []


def test_a_redirect_to_a_private_address_is_refused(client, me, catalog, live, use_site):
    site = FakeSite("newshop.tn")
    site.extra["/robots.txt"] = httpx.Response(302, headers={"location": "http://127.0.0.1/"})
    use_site(site)
    _refused(_post(client, me[1], "https://newshop.tn/"), "another website")


@pytest.mark.parametrize(
    "url,fragment",
    [
        ("ftp://shop.tn", "only http and https"),
        ("https://u:p@shop.tn", "user name or password"),
        ("https://shop.tn:8080", "standard web ports"),
        ("http://10.0.0.5", "private or local"),
        ("http://localhost", "private or local"),
    ],
)
def test_bad_links_do_not_touch_the_network(client, me, catalog, live, use_site, url, fragment):
    site = FakeSite()
    resolved = []
    clock = use_site(site)
    checker = app.dependency_overrides[get_shop_link_checker]()
    checker.resolver = lambda host: resolved.append(host) or [PUBLIC_IP]
    _refused(_post(client, me[1], url), fragment)
    assert resolved == [] and site.calls == [] and clock.now == 1000.0


def test_rate_limit_per_minute(client, me, catalog, live, use_site, rate_limit_on):
    use_site(FakeSite())
    statuses = [_post(client, me[1], "https://www.tunisianet.com.tn").status_code for _ in range(6)]
    assert statuses == [200] * 5 + [429]


def test_daily_cap_of_new_shops(client, db, me, catalog, live, use_site):
    site = FakeSite("newshop.tn")
    use_site(site)
    for n in range(shop_link.DAILY_NEW_SHOPS):
        db.add(Shop(name=f"S{n}", slug=f"cap-{n}", base_url=f"https://cap{n}.tn", domain=f"cap{n}.tn",
                    added_by_user_id=me[0].id, reader=ShopReader.WEB_CATALOG))
    db.flush()

    response = _post(client, me[1], "https://newshop.tn/")

    assert response.status_code == 429 and response.json()["error"]["code"] == "RATE_LIMITED"
    assert site.calls == []


def test_two_trials_at_most_run_at_once(client, me, catalog, live, use_site):
    use_site(FakeSite())
    held = [shop_link._TRIALS.acquire(), shop_link._TRIALS.acquire()]
    try:
        # the wait is one second by design; shorten it for the test
        original = shop_link._TRIALS
        response = _post(client, me[1], "https://newshop.tn/")
    finally:
        for _ in held:
            original.release()
    assert response.status_code == 429 and "Another shop" in response.json()["error"]["message"]


def test_a_concurrent_duplicate_becomes_existing(client, db, me, catalog, live, use_site, indexed, monkeypatch):
    use_site(FakeSite("newshop.tn"))
    db.add(Shop(name="Newshop", slug="newshop-tn", base_url="https://newshop.tn", domain="newshop.tn"))
    db.flush()
    real = shop_link.match_shop
    calls = []

    def first_call_misses(db_, domain):
        calls.append(domain)
        return None if len(calls) == 1 else real(db_, domain)

    monkeypatch.setattr(shop_link, "match_shop", first_call_misses)

    response = _post(client, me[1], "https://newshop.tn/")

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "existing"
    assert len(db.scalars(select(Shop).where(Shop.domain == "newshop.tn")).all()) == 1


def test_a_slug_never_takes_an_adapter_key(db, catalog):
    db.add(Shop(name="x", slug="tunisianet-com-tn", base_url="https://a.tn", domain="a.tn"))
    db.flush()
    assert shop_link._unique_slug(db, "tunisianet.com.tn") == "tunisianet-com-tn-2"
    assert shop_link._unique_slug(db, "newshop.tn") == "newshop-tn"


def test_deleting_the_user_keeps_the_shop(db, me):
    shop = Shop(name="Kept", slug="kept-tn", base_url="https://kept.tn", domain="kept.tn",
                added_by_user_id=me[0].id, reader=ShopReader.WEB_CATALOG,
                created_at=datetime.now(UTC))
    db.add(shop)
    db.flush()
    db.delete(me[0])
    db.flush()
    db.expire(shop)
    assert db.get(Shop, shop.id).added_by_user_id is None


def test_the_product_rows_are_saved_with_a_category(db, client, me, catalog, live, use_site, indexed):
    use_site(FakeSite("newshop.tn"))
    _post(client, me[1], "https://newshop.tn/")
    product = db.scalar(select(Product).where(Product.name.like("Laptop Model%")))
    assert product is not None and product.category_id is not None
