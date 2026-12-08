"""The shops of one scan are read at the same time.

These tests need real commits (each shop has its own session in its own
thread), so they write to the database and clean up after themselves instead
of using the rolled-back ``db`` fixture.
"""

import threading
import time
from decimal import Decimal

import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.catalog import Product, ProductOffer, Shop
from app.models.jobs import JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.models.user import User
from app.services.scan_runner import run_scan_job
from scripts.adapters.base import CatalogOffer, CatalogProduct

PREFIX = "zzpar"


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(settings, "scan_mode", "live")


@pytest.fixture
def committed():
    """Two shops, a user and a pending job, committed; everything removed afterwards."""
    with SessionLocal() as db:
        if db.scalar(select(Category).where(Category.name == "Laptops")) is None:
            db.add(Category(name="Laptops"))
        shops = [
            Shop(name=f"Par {n}", slug=f"{PREFIX}-{n}", base_url=f"https://{PREFIX}{n}.test", domain=f"{PREFIX}{n}.test")
            for n in ("a", "b")
        ]
        user = User(email=f"{PREFIX}@example.com", password_hash="x")
        db.add_all([*shops, user])
        db.flush()
        job = ScrapeJob(user_id=user.id, status=JobStatus.RUNNING)
        db.add(job)
        db.flush()
        db.add_all([ShopTask(job_id=job.id, shop_id=shop.id) for shop in shops])
        db.commit()
        ids = {"job": job.id, "user": user.id, "shops": [shop.id for shop in shops]}
    yield ids
    with SessionLocal() as db:
        db.execute(delete(ProductOffer).where(ProductOffer.shop_id.in_(ids["shops"])))
        db.execute(delete(Product).where(Product.catalog_key.startswith(PREFIX)))
        db.execute(delete(ShopTask).where(ShopTask.job_id == ids["job"]))
        db.execute(delete(ScrapeJob).where(ScrapeJob.id == ids["job"]))
        db.execute(delete(User).where(User.id == ids["user"]))
        db.execute(delete(Shop).where(Shop.id.in_(ids["shops"])))
        db.commit()


class TogetherAdapter:
    """Reads only once every shop of the scan is reading (a barrier): if the
    shops ran one after the other, the first would wait alone and fail."""

    def __init__(self, slug: str, barrier: threading.Barrier, started: dict[str, float]):
        self.slug, self.barrier, self.started = slug, barrier, started

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def products(self):
        self.started[self.slug] = time.monotonic()
        self.barrier.wait()
        # The same product in both shops: both threads save it at the same moment.
        return [CatalogProduct(f"{PREFIX}-same", "Same laptop", "Acme", None, "Laptops", {}, "https://img.test/s.jpg")]

    def offers(self):
        return [
            CatalogOffer(f"{PREFIX}-same", self.slug, f"{self.slug}-1", Decimal("999"), f"https://{self.slug}.test/1", "in_stock")
        ]


def test_shops_are_read_at_the_same_time_and_the_job_completes(live, committed):
    barrier = threading.Barrier(2, timeout=10)
    started: dict[str, float] = {}

    run_scan_job(
        committed["job"],
        adapter_factory=lambda slug, *_: TogetherAdapter(slug, barrier, started),
        embedder_factory=lambda: None,
        index_in_background=False,
    )

    with SessionLocal() as db:
        job = db.get(ScrapeJob, committed["job"])
        tasks = db.scalars(select(ShopTask).where(ShopTask.job_id == job.id)).all()
        assert [t.status for t in tasks] == [ShopTaskStatus.COMPLETED] * 2
        assert job.status == JobStatus.COMPLETED
        assert job.total_products == 2
        product = db.scalar(select(Product).where(Product.catalog_key == f"{PREFIX}-same"))
        offers = db.scalars(select(ProductOffer).where(ProductOffer.product_id == product.id)).all()
        assert sorted(o.shop_id for o in offers) == sorted(committed["shops"])
    assert set(started) == {f"{PREFIX}-a", f"{PREFIX}-b"}


def test_one_failing_shop_does_not_stop_the_other(live, committed):
    class Broken:
        def __enter__(self):
            raise RuntimeError("network down")

        def __exit__(self, *_):
            return False

    class Good(TogetherAdapter):
        def products(self):
            return [CatalogProduct(f"{PREFIX}-good", "Good laptop", "Acme", None, "Laptops", {}, None)]

        def offers(self):
            return [CatalogOffer(f"{PREFIX}-good", self.slug, "g1", Decimal("500"), f"https://{self.slug}.test/g", "in_stock")]

    def factory(slug, *_):
        return Broken() if slug.endswith("-a") else Good(slug, threading.Barrier(1), {})

    run_scan_job(committed["job"], adapter_factory=factory, embedder_factory=lambda: None, index_in_background=False)

    with SessionLocal() as db:
        job = db.get(ScrapeJob, committed["job"])
        statuses = {t.shop.slug: t.status for t in db.scalars(select(ShopTask).where(ShopTask.job_id == job.id))}
        assert statuses == {f"{PREFIX}-a": ShopTaskStatus.FAILED, f"{PREFIX}-b": ShopTaskStatus.COMPLETED}
        assert job.status == JobStatus.PARTIAL
