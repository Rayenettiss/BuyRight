"""A scan saves, scores-ready and indexes each product as it is read; newest-first
sort; the job WebSocket."""

import threading
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from qdrant_client import QdrantClient
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.security import create_access_token
from app.main import app
from app.models.catalog import Product, ProductOffer, Shop
from app.models.jobs import JobStatus, ScrapeJob, ShopTask, ShopTaskStatus
from app.models.profile import Category
from app.models.user import User
from app.schemas.products import ProductSort
from app.services import products as products_service
from app.services.embedder import FakeEmbedder
from app.services.scan_runner import run_scan_job
from scripts.adapters.base import CatalogOffer, CatalogProduct


@pytest.fixture(autouse=True)
def _whole_catalog(whole_catalog_scope: None) -> None:
    """These tests are not about the user's scope (see conftest)."""


NAME = "ZZLIVE"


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


def _shop(db, slug):
    shop = Shop(name=slug.title(), slug=slug, base_url=f"https://{slug}.test", domain=f"{slug}.test")
    db.add(shop)
    db.flush()
    return shop


def _user(db, email):
    user = User(email=email, password_hash="x")
    db.add(user)
    db.flush()
    return user


def _job(db, shop, user=None, status=JobStatus.RUNNING, task_status=ShopTaskStatus.PENDING):
    user = user or _user(db, f"live-{shop.slug}-{db.scalar(select(ScrapeJob.id).limit(1)) or 0}@example.com")
    job = ScrapeJob(user_id=user.id, status=status)
    db.add(job)
    db.flush()
    db.add(ShopTask(job_id=job.id, shop_id=shop.id, status=task_status))
    db.flush()
    return job, user


class StreamingAdapter:
    """Reads like the real adapter: events while collecting, nothing before."""

    def __init__(self, slug, options, count=3, hook=None, events=True):
        self.slug, self.options, self.count, self.hook, self.events = slug, options, count, hook, events
        self._cache = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def _collect(self):
        if self._cache is None:
            report = self.options.on_progress if self.events else None
            products, offers = [], []
            if report:
                report("plan", self.count + 1)
            for n in range(self.count):
                product = CatalogProduct(
                    f"{self.slug}-{n}", f"{NAME} laptop {n}", "Acme", f"Laptop number {n}", "Laptops", {"ram": "8 GB"},
                    f"https://{self.slug}.test/{n}.jpg",
                )
                offer = CatalogOffer(
                    f"{self.slug}-{n}", self.slug, f"ext-{n}", Decimal("999.5"), f"https://{self.slug}.test/{n}", "in_stock"
                )
                products.append(product)
                offers.append(offer)
                if report:
                    report("product", (product, offer))
                    if self.hook:
                        self.hook(n)
            if report:
                report("skipped", ("https://x.test/other", "not a product page"))
            self._cache = (products, offers)
        return self._cache

    def products(self):
        return self._collect()[0]

    def offers(self):
        return self._collect()[1]


def _task(db, job):
    db.expire_all()
    return db.scalar(select(ShopTask).where(ShopTask.job_id == job.id))


def test_products_are_saved_while_the_shop_is_still_being_read(db, live, category):
    shop = _shop(db, "live-save")
    job, user = _job(db, shop)
    seen = []

    def hook(n):
        listed, total, _ = products_service.list_products(db, user, search=NAME, page_size=100)
        found = db.scalar(select(ShopTask.products_found).where(ShopTask.job_id == job.id))
        saved = len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all())
        seen.append((n, total, found, saved))

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, o: StreamingAdapter(slug, o, hook=hook))

    assert [(n, total, found, saved) for n, total, found, saved in seen] == [
        (0, 1, 1, 1), (1, 2, 2, 2), (2, 3, 3, 3)
    ]
    task = _task(db, job)
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 3
    # the end-of-shop save changed nothing: still 3 offers
    assert len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all()) == 3


def test_an_adapter_without_events_is_still_saved_at_the_end(db, live, category):
    shop = _shop(db, "live-noevents")
    job, _ = _job(db, shop)

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, o: StreamingAdapter(slug, o, events=False))

    task = _task(db, job)
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 3
    assert len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all()) == 3


def _index_run(db, shop, qdrant, embedder, count=10, hook=None):
    job, _ = _job(db, shop, user=_user(db, f"live-idx-{datetime.now().timestamp()}@example.com"))
    run_scan_job(
        job.id,
        session=db,
        adapter_factory=lambda slug, o: StreamingAdapter(slug, o, count=count, hook=hook),
        embedder_factory=lambda: embedder,
        qdrant_factory=lambda: qdrant,
        index_in_background=False,  # the test session cannot be shared with a thread
    )
    return job


def test_products_are_indexed_in_batches_and_not_embedded_again(db, live, category):
    shop = _shop(db, "live-index")
    qdrant, embedder = QdrantClient(":memory:"), FakeEmbedder()
    counts = {}

    def hook(n):
        if n == 7:  # 8 products read: one batch went out before the shop ended
            counts["mid"] = qdrant.count(settings.qdrant_products_collection).count

    job = _index_run(db, shop, qdrant, embedder, hook=hook)

    assert counts["mid"] == 8
    assert qdrant.count(settings.qdrant_products_collection).count == 10
    assert qdrant.count(settings.qdrant_chunks_collection).count >= 10
    assert _task(db, job).status == ShopTaskStatus.COMPLETED
    embedded = embedder.passages_embedded
    assert embedded > 0

    _index_run(db, shop, qdrant, embedder)  # the same shop read again

    assert embedder.passages_embedded == embedded
    assert qdrant.count(settings.qdrant_products_collection).count == 10


class _BrokenQdrant:
    def __getattr__(self, name):
        raise ConnectionError("qdrant is down")


@pytest.mark.parametrize(
    ("embedder", "qdrant"),
    [
        pytest.param(None, QdrantClient(":memory:"), id="no embedding model"),
        pytest.param(FakeEmbedder(), _BrokenQdrant(), id="qdrant raises"),
    ],
)
def test_an_indexing_failure_never_fails_the_scan(db, live, category, embedder, qdrant):
    shop = _shop(db, f"live-broken-{'a' if embedder is None else 'b'}")
    job = _index_run(db, shop, qdrant, embedder, count=9)

    task = _task(db, job)
    assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 9
    assert len(db.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop.id)).all()) == 9


# --- sort=newest ---------------------------------------------------------------


def test_sort_newest_orders_by_the_freshest_offer_and_exposes_last_seen_at(
    db, client, category, monkeypatch
):
    monkeypatch.setitem(app.dependency_overrides, get_optional_qdrant, lambda: None)
    monkeypatch.setitem(app.dependency_overrides, get_embedder, lambda: None)
    user = _user(db, "newest@example.com")
    headers = {"Authorization": f"Bearer {create_access_token(user.id)}"}
    shop_a, shop_b = _shop(db, "newest-a"), _shop(db, "newest-b")
    now = datetime.now(UTC).replace(microsecond=0)
    # name -> last_checked_at of each of its offers (one per shop)
    plan = {
        "old": [now - timedelta(days=3)],
        "fresh": [now - timedelta(days=2), now - timedelta(hours=1)],
        "middle": [now - timedelta(days=1)],
        "never": [None],
    }
    created = {}
    for name, stamps in plan.items():
        product = Product(
            catalog_key=f"newest-{name}",
            name=f"{NAME}N {name}",
            category_id=category.id,
            image_url=f"https://img.test/newest-{name}.jpg",
        )
        db.add(product)
        db.flush()
        for shop, stamp in zip((shop_a, shop_b), stamps, strict=False):
            db.add(
                ProductOffer(
                    product_id=product.id, shop_id=shop.id, external_id=f"{name}-{shop.slug}", price=Decimal("10"),
                    currency="TND", product_url=f"https://x.test/{name}", availability="in_stock", last_checked_at=stamp,
                )
            )
        created[name] = product.id
    db.flush()

    response = client.get("/api/v1/products", params={"search": f"{NAME}N", "sort": "newest"}, headers=headers)

    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["name"].split()[-1] for i in items] == ["fresh", "middle", "old", "never"]
    assert items[0]["last_seen_at"] == (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    assert items[-1]["last_seen_at"] is None
    other = client.get("/api/v1/products", params={"search": f"{NAME}N", "sort": "price_asc"}, headers=headers)
    assert all("last_seen_at" in i for i in other.json()["items"])
    assert {i["id"] for i in other.json()["items"]} == set(created.values())


# --- WebSocket -------------------------------------------------------------------


def _ws_url(job_id):
    return f"/api/v1/jobs/{job_id}/ws"


def _auth(user_id=None, token=None):
    return {"type": "auth", "token": token or create_access_token(user_id)}


def _close_code(ws):
    with pytest.raises(WebSocketDisconnect) as info:
        ws.receive_json()
    return info.value.code


@pytest.fixture
def finished_job(db):
    shop = _shop(db, "ws-done")
    job, user = _job(db, shop, status=JobStatus.COMPLETED, task_status=ShopTaskStatus.COMPLETED)
    job.total_products = 4
    task = db.scalar(select(ShopTask).where(ShopTask.job_id == job.id))
    task.products_found = 4
    db.flush()
    return job, user


def test_a_finished_job_gets_snapshot_then_done_and_a_normal_close(client, finished_job):
    job, user = finished_job
    with client.websocket_connect(_ws_url(job.id)) as ws:
        ws.send_json(_auth(user.id))
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot" and snapshot["id"] == job.id
        assert snapshot["status"] == "completed" and snapshot["progress_pct"] == 100
        assert snapshot["shop_tasks"][0]["progress_pct"] == 100
        assert snapshot["shop_tasks"][0]["products_found"] == 4
        assert ws.receive_json() == {"type": "done", "status": "completed", "total_products": 4}
        assert _close_code(ws) == 1000


def test_websocket_auth_errors(db, client, finished_job):
    job, user = finished_job
    stranger = _user(db, "ws-stranger@example.com")
    cases = [
        ({"type": "hello"}, job.id, 4401),
        ({"type": "auth"}, job.id, 4401),
        (_auth(token="not-a-token"), job.id, 4401),
        (_auth(stranger.id), job.id, 4404),  # not their job
        (_auth(user.id), job.id + 100000, 4404),
    ]
    for message, job_id, code in cases:
        with client.websocket_connect(_ws_url(job_id)) as ws:
            ws.send_json(message)
            assert _close_code(ws) == code, message


def test_a_scan_streams_snapshot_task_product_job_and_done(db, client, live, category, monkeypatch):
    monkeypatch.setattr("app.routers.jobs.POLL_SECONDS", 30.0)
    shop = _shop(db, "ws-live")
    job, user = _job(db, shop)
    errors = []

    def scan():
        try:
            run_scan_job(job.id, session=db, adapter_factory=lambda slug, o: StreamingAdapter(slug, o, count=3))
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    with client.websocket_connect(_ws_url(job.id)) as ws:
        ws.send_json(_auth(user.id))
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot" and snapshot["status"] == "running"
        assert snapshot["progress_pct"] == 0
        assert snapshot["shop_tasks"][0]["pages_planned"] == 0
        worker = threading.Thread(target=scan)
        worker.start()
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "done":
                break
        worker.join()
        assert _close_code(ws) == 1000

    assert not errors
    kinds = [e["type"] for e in events]
    products = [e for e in events if e["type"] == "product"]
    assert [p["name"] for p in products] == [f"{NAME} laptop {n}" for n in range(3)]
    assert products[0]["price"] == "999.5" and products[0]["category"] == "Laptops"
    assert products[0]["task_id"] == snapshot["shop_tasks"][0]["id"] and products[0]["shop_name"] == shop.name
    tasks = [e for e in events if e["type"] == "task"]
    assert tasks[0]["status"] == "running"
    assert tasks[-1]["status"] == "completed" and tasks[-1]["progress_pct"] == 100
    assert tasks[-1]["products_found"] == 3 and tasks[-1]["pages_planned"] == 4
    assert any(0 < t["progress_pct"] < 100 for t in tasks) or len(tasks) >= 2
    assert kinds.index("job") < kinds.index("done") == len(kinds) - 1
    assert events[-1] == {"type": "done", "status": "completed", "total_products": 3}
    assert [e for e in events if e["type"] == "job"][-1]["progress_pct"] == 100


def test_a_scan_does_not_wait_for_a_slow_embedder(live, monkeypatch):
    """Indexing runs in its own thread: saving and events are not delayed by the model.

    Uses committed rows (the worker has its own session), removed at the end.
    """
    import time

    from sqlalchemy import delete

    from app.core.db import SessionLocal
    from app.services.scan_events import hub

    published, release = [], threading.Event()
    real_publish = hub.publish
    monkeypatch.setattr(hub, "publish", lambda job_id, event: (published.append(event["type"]), real_publish(job_id, event))[1])

    class SlowEmbedder(FakeEmbedder):
        def embed_passages(self, texts):
            release.wait(10)  # the model "is loading"
            return super().embed_passages(texts)

    qdrant, embedder = QdrantClient(":memory:"), SlowEmbedder()
    suffix = str(int(time.time() * 1000))
    with SessionLocal() as setup:
        category = setup.scalar(select(Category).where(Category.name == "Laptops"))
        made_category = category is None
        if made_category:
            category = Category(name="Laptops")
            setup.add(category)
        shop = _shop(setup, f"live-slow-{suffix}")
        user = _user(setup, f"live-slow-{suffix}@example.com")
        job, _ = _job(setup, shop, user=user)
        setup.commit()
        shop_id, user_id, job_id, category_id = shop.id, user.id, job.id, category.id

    try:
        started = time.monotonic()
        run_scan_job(
            job_id,
            adapter_factory=lambda slug, o: StreamingAdapter(slug, o, count=10),
            embedder_factory=lambda: embedder,
            qdrant_factory=lambda: qdrant,
        )
        elapsed = time.monotonic() - started
        # The embedder is still blocked, yet the shop is read, saved and reported.
        assert not release.is_set() and elapsed < 5
        assert published.count("product") == 10 and published[-1] == "done"
        with SessionLocal() as check:
            assert len(check.scalars(select(ProductOffer).where(ProductOffer.shop_id == shop_id)).all()) == 10
            task = check.scalar(select(ShopTask).where(ShopTask.job_id == job_id))
            assert task.status == ShopTaskStatus.COMPLETED and task.products_found == 10
        assert qdrant.collection_exists(settings.qdrant_products_collection) is False or (
            qdrant.count(settings.qdrant_products_collection).count == 0
        )
        release.set()  # the model is ready: the worker catches up
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            if qdrant.collection_exists(settings.qdrant_products_collection) and (
                qdrant.count(settings.qdrant_products_collection).count == 10
            ):
                break
            time.sleep(0.1)
        assert qdrant.count(settings.qdrant_products_collection).count == 10
    finally:
        release.set()
        time.sleep(0.3)
        with SessionLocal() as clean:
            ids = clean.scalars(select(Product.id).join(ProductOffer).where(ProductOffer.shop_id == shop_id)).all()
            from app.models.catalog import ProductChunk

            clean.execute(delete(ProductChunk).where(ProductChunk.product_id.in_(ids)))
            clean.execute(delete(ProductOffer).where(ProductOffer.shop_id == shop_id))
            clean.execute(delete(Product).where(Product.id.in_(ids)))
            clean.execute(delete(ShopTask).where(ShopTask.job_id == job_id))
            clean.execute(delete(ScrapeJob).where(ScrapeJob.id == job_id))
            clean.execute(delete(Shop).where(Shop.id == shop_id))
            clean.execute(delete(User).where(User.id == user_id))
            if made_category:
                clean.execute(delete(Category).where(Category.id == category_id))
            clean.commit()


def test_offers_saved_as_read_keep_their_own_time_so_newest_puts_the_last_read_first(db, live, category):
    shop = _shop(db, "live-ties")
    job, user = _job(db, shop)
    stamps = []

    def hook(n):
        stamps.append(db.scalar(select(ProductOffer.last_checked_at).where(ProductOffer.external_id == f"ext-{n}", ProductOffer.shop_id == shop.id)))

    run_scan_job(job.id, session=db, adapter_factory=lambda slug, o: StreamingAdapter(slug, o, count=4, hook=hook))

    db.expire_all()
    after = [
        db.scalar(select(ProductOffer.last_checked_at).where(ProductOffer.external_id == f"ext-{n}", ProductOffer.shop_id == shop.id))
        for n in range(4)
    ]
    assert after == stamps and len(set(stamps)) == 4  # the end-of-shop pass rewrote nothing
    listed, _, _ = products_service.list_products(db, user, search=NAME, sort=ProductSort.NEWEST, page_size=100)
    assert [p.product.name for p in listed] == [f"{NAME} laptop {n}" for n in (3, 2, 1, 0)]


def test_newest_ties_go_to_the_higher_id(db, category):
    shop = _shop(db, "live-tie-id")
    user = _user(db, "live-tie-id@example.com")
    stamp = datetime.now(UTC)
    for n in range(3):
        product = Product(
            catalog_key=f"tie-{n}",
            name=f"{NAME}T {n}",
            category_id=category.id,
            image_url=f"https://img.test/tie-{n}.jpg",
        )
        db.add(product)
        db.flush()
        db.add(ProductOffer(product_id=product.id, shop_id=shop.id, external_id=f"t{n}", price=Decimal("5"),
                            currency="TND", product_url="https://x.test/t", availability="in_stock", last_checked_at=stamp))
    db.flush()
    listed, _, _ = products_service.list_products(db, user, search=f"{NAME}T", sort=ProductSort.NEWEST)
    assert [p.product.name for p in listed] == [f"{NAME}T {n}" for n in (2, 1, 0)]
