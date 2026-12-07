"""The scan runner: live read first, saved products as the fallback, else the shop fails."""

from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.models.catalog import Product, ProductOffer, Shop
from app.models.jobs import JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.models.user import User
from app.services.scan_runner import run_scan_job, save_collected
from scripts.adapters.base import CatalogOffer, CatalogProduct


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(settings, "scan_mode", "live")


@pytest.fixture
def category(db):
    existing = db.scalar(select(Category).where(Category.name == "Laptops"))
    if existing:
        return existing
    category = Category(name="Laptops")
    db.add(category)
    db.flush()
    return category


def _shop(db, slug: str) -> Shop:
    shop = Shop(name=slug.title(), slug=slug, base_url=f"https://{slug}.test", domain=f"{slug}.test")
    db.add(shop)
    db.flush()
    return shop


def _job(db, shops: list[Shop]) -> ScrapeJob:
    user = User(email=f"scan-{shops[0].slug}@example.com", password_hash="x")
    db.add(user)
    db.flush()
    job = ScrapeJob(user_id=user.id, status=JobStatus.RUNNING)
    db.add(job)
    db.flush()
    for shop in shops:
        db.add(ShopTask(job_id=job.id, shop_id=shop.id))
    db.flush()
    return job


def _saved_offer(db, shop: Shop, category: Category, key: str, availability="in_stock") -> None:
    product = Product(catalog_key=key, name=key, category_id=category.id)
    db.add(product)
    db.flush()
    db.add(
        ProductOffer(
            product_id=product.id, shop_id=shop.id, external_id=key, price=Decimal("100"),
            currency="TND", product_url=f"https://x.test/{key}", availability=availability,
        )
    )
    db.flush()


class FakeAdapter:
    def __init__(self, slug: str, count: int = 2, error: Exception | None = None):
        self.slug, self.count, self.error = slug, count, error

    def __enter__(self):
        if self.error:
            raise self.error
        return self

    def __exit__(self, *_):
        return False

    def products(self):
        return [
            CatalogProduct(f"{self.slug}-{n}", f"Laptop {n}", "Acme", None, "Laptops", {}) for n in range(self.count)
        ]

    def offers(self):
        return [
            CatalogOffer(f"{self.slug}-{n}", self.slug, f"ext-{n}", Decimal("999.5"), f"https://{self.slug}.test/{n}", "in_stock")
            for n in range(self.count)
        ]


def _tasks(db, job) -> dict[str, ShopTask]:
    db.expire_all()
    return {t.shop.slug: t for t in db.scalars(select(ShopTask).where(ShopTask.job_id == job.id))}


def test_a_live_read_saves_products_and_completes_the_shop(db, live, category):
    shop = _shop(db, "scan-live-ok")
    job = _job(db, [shop])

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, *_: FakeAdapter(slug, count=3))

    task = _tasks(db, job)["scan-live-ok"]
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 3
    assert task.error_message is None
    assert db.get(ScrapeJob, job.id).status == JobStatus.COMPLETED
    assert db.get(ScrapeJob, job.id).total_products == 3
    assert db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all().__len__() == 3


def test_reading_twice_updates_instead_of_duplicating(db, live, category):
    shop = _shop(db, "scan-live-twice")
    save_collected(db, shop, FakeAdapter(shop.slug).products(), FakeAdapter(shop.slug).offers())
    save_collected(db, shop, FakeAdapter(shop.slug).products(), FakeAdapter(shop.slug).offers())

    assert len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all()) == 2


def test_when_the_live_read_fails_the_saved_products_are_used_but_task_is_not_a_full_success(db, live, category):
    shop = _shop(db, "scan-fallback")
    _saved_offer(db, shop, category, "scan-fallback-a")
    _saved_offer(db, shop, category, "scan-fallback-b")
    _saved_offer(db, shop, category, "scan-fallback-gone", availability="unavailable")
    job = _job(db, [shop])

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, *_: FakeAdapter(slug, error=RuntimeError("HTTP 403 refused")))

    task = _tasks(db, job)["scan-fallback"]
    # Live read failed: do not report as a complete live success.
    assert task.status == ShopTaskStatus.FAILED
    assert task.products_found == 2  # saved catalog products still available for transparency
    assert "Live scan unavailable" in task.error_message and "403" in task.error_message
    assert "products already saved" in task.error_message
    # Single-shop fallback means the job is not a full live success.
    assert db.get(ScrapeJob, job.id).status == JobStatus.FAILED


def test_a_shop_with_no_live_read_and_no_saved_products_fails(db, live, category):
    shop = _shop(db, "scan-empty")
    job = _job(db, [shop])

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, *_: FakeAdapter(slug, error=RuntimeError("timeout")))

    task = _tasks(db, job)["scan-empty"]
    assert task.status == ShopTaskStatus.FAILED and "timeout" in task.error_message
    assert db.get(ScrapeJob, job.id).status == JobStatus.FAILED


def test_one_failed_shop_makes_the_job_partial(db, live, category):
    good, bad = _shop(db, "scan-mix-good"), _shop(db, "scan-mix-bad")
    job = _job(db, [good, bad])

    def factory(slug, *_):
        return FakeAdapter(slug) if slug == "scan-mix-good" else FakeAdapter(slug, error=RuntimeError("down"))

    run_scan_job(job.id, session=db, adapter_factory=factory)

    statuses = {slug: t.status for slug, t in _tasks(db, job).items()}
    assert statuses == {"scan-mix-good": ShopTaskStatus.COMPLETED, "scan-mix-bad": ShopTaskStatus.FAILED}
    assert db.get(ScrapeJob, job.id).status == JobStatus.PARTIAL


def test_a_read_that_returns_nothing_falls_back_to_the_saved_products(db, live, category):
    shop = _shop(db, "scan-nothing")
    _saved_offer(db, shop, category, "scan-nothing-a")
    job = _job(db, [shop])

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, *_: FakeAdapter(slug, count=0))

    task = _tasks(db, job)["scan-nothing"]
    # Live read returned nothing: fallback keeps saved products but is not a live success.
    assert task.status == ShopTaskStatus.FAILED and task.products_found == 1
    assert "Live scan unavailable" in task.error_message
    assert "no products" in task.error_message
    assert db.get(ScrapeJob, job.id).status == JobStatus.FAILED


def test_catalog_mode_never_calls_the_adapter(db, category):
    shop = _shop(db, "scan-catalog-mode")
    _saved_offer(db, shop, category, "scan-catalog-mode-a")
    job = _job(db, [shop])

    def factory(_slug, *_):
        raise AssertionError("the adapter must not be used in catalog mode")

    run_scan_job(job.id, session=db, adapter_factory=factory)

    task = _tasks(db, job)["scan-catalog-mode"]
    # Catalog mode intentionally uses saved products (live scan disabled, not a live failure).
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 1
    assert "Live scan disabled" in task.error_message
    assert "products already saved" in task.error_message


def test_a_shop_without_an_adapter_uses_the_saved_products(db, live, category):
    shop = _shop(db, "scan-no-adapter")
    _saved_offer(db, shop, category, "scan-no-adapter-a")
    job = _job(db, [shop])

    run_scan_job(job.id, session=db)  # the real factory: this slug has no adapter

    task = _tasks(db, job)["scan-no-adapter"]
    assert task.status == ShopTaskStatus.FAILED and task.products_found == 1
    assert "Live scan unavailable" in task.error_message
    assert "products already saved" in task.error_message
    assert db.get(ScrapeJob, job.id).status == JobStatus.FAILED


def test_products_of_an_unknown_category_go_to_accessories(db, category):
    accessories = db.scalar(select(Category).where(Category.name == "Accessories"))
    if accessories is None:
        accessories = Category(name="Accessories")
        db.add(accessories)
        db.flush()
    shop = _shop(db, "scan-unknown-category")
    products = [CatalogProduct("k1", "Thing", None, None, "No Such Category", {})]
    offers = [CatalogOffer("k1", shop.slug, "e1", Decimal("5"), "https://x.test/1")]

    assert save_collected(db, shop, products, offers) == 1
    saved = db.scalar(select(Product).where(Product.catalog_key == "k1"))
    assert saved.category_id == accessories.id


def test_an_unknown_job_is_ignored(db):
    run_scan_job(999_999_999, session=db)
