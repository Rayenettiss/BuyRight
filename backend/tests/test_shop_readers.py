"""Shops added by link are read like any other shop, always behind the SSRF guard (M6-03)."""

import httpx
import pytest
from sqlalchemy import select

from app.core import safe_http
from app.core.config import settings
from app.core.safe_http import GuardedTransport, HostNotFoundError
from app.models.catalog import ProductOffer, Shop
from app.models.enums import ShopReader
from app.models.jobs import JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.models.user import User
from app.services import offer_check, scan_runner, search
from app.services.scan_runner import ScanOptions, default_adapter_factory, run_scan_job
from scripts.adapters.tunisianet import TunisianetAdapter
from scripts.adapters.web_catalog import WebCatalogAdapter
from tests.fake_shop_site import PUBLIC_IP, FakeSite


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("scripts.adapters.web_catalog.time.sleep", lambda s: None)


def _shop(db, slug, reader=ShopReader.BUILTIN, domain=None):
    domain = domain or f"{slug}.test"
    shop = Shop(name=slug.title(), slug=slug, base_url=f"https://{domain}", domain=domain, reader=reader)
    db.add(shop)
    db.flush()
    return shop


def test_scannable_shops_counts_user_added_shops_with_a_reader(db):
    added = _shop(db, "r-added", ShopReader.WEB_CATALOG)
    unknown = _shop(db, "r-unknown")
    known = _shop(db, "tunisianet")

    able, left_out = search.scannable_shops(db, [added.id, unknown.id, known.id])

    assert set(able) == {added.id, known.id}
    assert left_out == [unknown.id]


@pytest.mark.parametrize(
    ("slug", "reader", "expected"),
    [
        ("tunisianet", ShopReader.BUILTIN, True),
        ("anything", ShopReader.WEB_CATALOG, True),
        ("anything", ShopReader.BUILTIN, False),
    ],
)
def test_has_live_reader(slug, reader, expected):
    assert scan_runner.has_live_reader(slug, reader) is expected


def test_the_factory_builds_a_guarded_generic_reader_for_user_added_shops():
    options = ScanOptions(reader=ShopReader.WEB_CATALOG, base_url="https://x.tn", max_products=7)
    adapter = default_adapter_factory("x-tn", options)
    try:
        assert type(adapter) is WebCatalogAdapter
        assert isinstance(adapter.transport, GuardedTransport)
        assert adapter.base_url == "https://x.tn" and adapter.max_pages == 7
    finally:
        adapter.close()


def test_a_builtin_slug_still_gets_its_adapter_and_a_user_added_one_is_still_guarded():
    builtin = default_adapter_factory("tunisianet", ScanOptions())
    try:
        assert isinstance(builtin, TunisianetAdapter)
    finally:
        builtin.close()
    # Even with an adapter key as its slug, a WEB_CATALOG shop is read behind the guard.
    guarded = default_adapter_factory(
        "tunisianet", ScanOptions(reader=ShopReader.WEB_CATALOG, base_url="https://evil.tn")
    )
    try:
        assert type(guarded) is WebCatalogAdapter
        assert isinstance(guarded.transport, GuardedTransport)
    finally:
        guarded.close()


def test_an_unknown_builtin_slug_has_no_reader():
    with pytest.raises(LookupError):
        default_adapter_factory("nobody", ScanOptions())


def test_the_offer_checker_is_guarded_for_user_added_shops(db):
    added = _shop(db, "r-check", ShopReader.WEB_CATALOG)
    checker = offer_check.default_checker_factory(added)
    try:
        assert isinstance(checker.transport, GuardedTransport) and checker.max_pages == 1
    finally:
        checker.close()
    builtin = offer_check.default_checker_factory(_shop(db, "tunisianet2"))
    assert builtin is None
    real = offer_check.default_checker_factory(_shop(db, "spacenet", domain="spacenet.tn"))
    try:
        assert not isinstance(real.transport, GuardedTransport)
    finally:
        real.close()


# ---------- a scan job of a user-added shop ----------


@pytest.fixture
def scan_setup(db, monkeypatch):
    monkeypatch.setattr(settings, "scan_mode", "live")
    if db.scalar(select(Category).where(Category.name == "Laptops")) is None:
        db.add(Category(name="Laptops"))
    shop = _shop(db, "r-scan", ShopReader.WEB_CATALOG, domain="newshop.tn")
    user = User(email="r-scan@example.com", password_hash="x")
    db.add(user)
    db.flush()
    job = ScrapeJob(user_id=user.id, status=JobStatus.RUNNING)
    db.add(job)
    db.flush()
    db.add(ShopTask(job_id=job.id, shop_id=shop.id))
    db.flush()
    return shop, job


def test_a_scan_reads_a_user_added_shop_through_the_guard(db, scan_setup, monkeypatch):
    shop, job = scan_setup
    site = FakeSite("newshop.tn", products=4)
    monkeypatch.setattr(safe_http, "resolve_host", lambda host: [PUBLIC_IP])
    monkeypatch.setattr(safe_http, "default_inner_transport", lambda: httpx.MockTransport(site.handler))

    run_scan_job(job.id, session=db, index_in_background=False, embedder_factory=lambda: None)

    db.expire_all()
    task = db.scalar(select(ShopTask).where(ShopTask.job_id == job.id))
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 4
    assert len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all()) == 4
    assert len(site.product_calls) == 4


def test_a_scan_of_a_user_added_shop_that_now_points_to_a_private_address(db, scan_setup, monkeypatch):
    shop, job = scan_setup
    site = FakeSite("newshop.tn")
    monkeypatch.setattr(safe_http, "resolve_host", lambda host: ["10.0.0.7"])
    monkeypatch.setattr(safe_http, "default_inner_transport", lambda: httpx.MockTransport(site.handler))

    run_scan_job(job.id, session=db, index_in_background=False, embedder_factory=lambda: None)

    db.expire_all()
    task = db.scalar(select(ShopTask).where(ShopTask.job_id == job.id))
    assert task.status == ShopTaskStatus.FAILED
    assert "private" in task.error_message.lower() or "local" in task.error_message.lower()
    assert site.calls == []


def test_the_runner_passes_reader_and_base_url_to_the_factory(db, scan_setup):
    shop, job = scan_setup
    seen = []

    class Empty:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def products(self):
            return []

        def offers(self):
            return []

    def factory(slug, options):
        seen.append(options)
        return Empty()

    run_scan_job(job.id, session=db, adapter_factory=factory, index_in_background=False, embedder_factory=lambda: None)

    assert seen[0].reader == ShopReader.WEB_CATALOG and seen[0].base_url == shop.base_url


def test_resolve_host_failure_in_a_scan_is_reported(db, scan_setup, monkeypatch):
    shop, job = scan_setup

    def no_dns(host):
        raise HostNotFoundError("gone")

    monkeypatch.setattr(safe_http, "resolve_host", no_dns)
    run_scan_job(job.id, session=db, index_in_background=False, embedder_factory=lambda: None)
    db.expire_all()
    assert db.scalar(select(ShopTask).where(ShopTask.job_id == job.id)).status == ShopTaskStatus.FAILED
