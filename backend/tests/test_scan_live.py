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


def _track(db, kind, obj_id):
    created = db.info.setdefault("created", {"users": [], "shops": [], "categories": [], "jobs": []})
    created.setdefault(kind, []).append(obj_id)


def _is_ws_db(db):
    return isinstance(db.info.get("created"), dict)


def _shop(db, slug):
    shop = Shop(name=slug.title(), slug=slug, base_url=f"https://{slug}.test", domain=f"{slug}.test")
    db.add(shop)
    if _is_ws_db(db):
        db.commit()  # visible to WS sessions that use separate DB connections (P1.2)
        db.refresh(shop)
        _track(db, "shops", shop.id)
    else:
        db.flush()
    return shop


def _user(db, email):
    user = User(email=email, password_hash="x")
    db.add(user)
    if _is_ws_db(db):
        db.commit()  # visible to WS sessions that use separate DB connections (P1.2)
        db.refresh(user)
        _track(db, "users", user.id)
    else:
        db.flush()
    return user


def _job(db, shop, user=None, status=JobStatus.RUNNING, task_status=ShopTaskStatus.PENDING):
    user = user or _user(db, f"live-{shop.slug}-{db.scalar(select(ScrapeJob.id).limit(1)) or 0}@example.com")
    job = ScrapeJob(user_id=user.id, status=status)
    db.add(job)
    db.flush()
    db.add(ShopTask(job_id=job.id, shop_id=shop.id, status=task_status))
    if _is_ws_db(db):
        db.commit()  # visible to WS sessions that use separate DB connections (P1.2)
        db.refresh(job)
        db.refresh(user)
        _track(db, "jobs", job.id)
    else:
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
def finished_job(ws_db):
    shop = _shop(ws_db, "ws-done")
    job, user = _job(ws_db, shop, status=JobStatus.COMPLETED, task_status=ShopTaskStatus.COMPLETED)
    job.total_products = 4
    task = ws_db.scalar(select(ShopTask).where(ShopTask.job_id == job.id))
    task.products_found = 4
    ws_db.commit()  # visible to WS sessions that use separate DB connections (P1.2)
    ws_db.refresh(job)
    ws_db.refresh(user)
    return job, user


def test_a_finished_job_gets_snapshot_then_done_and_a_normal_close(ws_client, finished_job):
    job, user = finished_job
    with ws_client.websocket_connect(_ws_url(job.id)) as ws:
        ws.send_json(_auth(user.id))
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot" and snapshot["id"] == job.id
        assert snapshot["status"] == "completed" and snapshot["progress_pct"] == 100
        assert snapshot["shop_tasks"][0]["progress_pct"] == 100
        assert snapshot["shop_tasks"][0]["products_found"] == 4
        assert ws.receive_json() == {"type": "done", "status": "completed", "total_products": 4}
        assert _close_code(ws) == 1000


def test_websocket_auth_errors(ws_db, ws_client, finished_job):
    job, user = finished_job
    stranger = _user(ws_db, "ws-stranger@example.com")
    cases = [
        ({"type": "hello"}, job.id, 4401),
        ({"type": "auth"}, job.id, 4401),
        (_auth(token="not-a-token"), job.id, 4401),
        (_auth(stranger.id), job.id, 4404),  # not their job
        (_auth(user.id), job.id + 100000, 4404),
    ]
    for message, job_id, code in cases:
        with ws_client.websocket_connect(_ws_url(job_id)) as ws:
            ws.send_json(message)
            assert _close_code(ws) == code, message


def test_websocket_supports_multiple_concurrent_clients_for_finished_job(ws_client, finished_job):
    job, user = finished_job
    with ws_client.websocket_connect(_ws_url(job.id)) as ws1, ws_client.websocket_connect(_ws_url(job.id)) as ws2:
        ws1.send_json(_auth(user.id))
        ws2.send_json(_auth(user.id))

        snap1 = ws1.receive_json()
        snap2 = ws2.receive_json()
        assert snap1["type"] == "snapshot" and snap1["id"] == job.id
        assert snap2["type"] == "snapshot" and snap2["id"] == job.id

        done1 = ws1.receive_json()
        done2 = ws2.receive_json()
        assert done1 == {"type": "done", "status": "completed", "total_products": 4}
        assert done2 == {"type": "done", "status": "completed", "total_products": 4}
        assert _close_code(ws1) == 1000
        assert _close_code(ws2) == 1000


def test_a_scan_streams_snapshot_task_product_job_and_done(ws_db, ws_client, live, monkeypatch):
    monkeypatch.setattr("app.routers.jobs.POLL_SECONDS", 30.0)
    # category needed so live saver can map product category; created only for this WS test.
    category = ws_db.scalar(select(Category).where(Category.name == "Laptops"))
    if category is None:
        category = Category(name="Laptops")
        ws_db.add(category)
        ws_db.commit()
        ws_db.refresh(category)
        _track(ws_db, "categories", category.id)
    shop = _shop(ws_db, "ws-live")
    job, user = _job(ws_db, shop)
    errors = []

    def scan():
        try:
            # No shared test Session across threads: run_scan_job opens its own session.
            run_scan_job(job.id, adapter_factory=lambda slug, o: StreamingAdapter(slug, o, count=3))
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    with ws_client.websocket_connect(_ws_url(job.id)) as ws:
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


def test_a_scan_does_not_wait_for_a_slow_embedder(ws_db, ws_sessionmaker, live, monkeypatch):
    """Indexing runs in its own thread: saving and events are not delayed by the model.

    Uses committed rows on dedicated buyright_test (worker has its own session), removed at the end.
    """
    import time

    from sqlalchemy import delete

    import app.routers.jobs as jobs_router
    import app.services.scan_runner as scan_runner
    from app.services.scan_events import hub

    # P1.2 safety in this test too: independent sessions only, on buyright_test.
    monkeypatch.setattr(jobs_router, "SessionLocal", ws_sessionmaker)
    monkeypatch.setattr(scan_runner, "SessionLocal", ws_sessionmaker)

    published, release = [], threading.Event()
    real_publish = hub.publish
    monkeypatch.setattr(hub, "publish", lambda job_id, event: (published.append(event["type"]), real_publish(job_id, event))[1])

    class SlowEmbedder(FakeEmbedder):
        def embed_passages(self, texts):
            release.wait(10)  # the model "is loading"
            return super().embed_passages(texts)

    qdrant, embedder = QdrantClient(":memory:"), SlowEmbedder()
    suffix = str(int(time.time() * 1000))
    with ws_sessionmaker() as setup:
        from app.models.catalog import ProductChunk
        before = {
            "products": set(setup.scalars(select(Product.id)).all()),
            "offers": set(setup.scalars(select(ProductOffer.id)).all()),
            "chunks": set(setup.scalars(select(ProductChunk.id)).all()),
        }
        category = setup.scalar(select(Category).where(Category.name == "Laptops"))
        made_category = False
        if category is None:
            category = Category(name="Laptops")
            setup.add(category)
            setup.flush()
            made_category = True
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
        with ws_sessionmaker() as check:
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
        with ws_sessionmaker() as clean:
            from app.models.catalog import ProductChunk

            # Identify only rows created by this test (scan may upsert preexisting products).
            offer_ids = [
                i for i in clean.scalars(select(ProductOffer.id).where(ProductOffer.shop_id == shop_id)).all()
                if i not in before["offers"]
            ]
            affected_product_ids = set(
                clean.scalars(select(ProductOffer.product_id).where(ProductOffer.shop_id == shop_id)).all()
            )
            product_ids = [i for i in affected_product_ids if i not in before["products"]]
            chunk_ids = []
            if product_ids:
                chunk_ids.extend(clean.scalars(select(ProductChunk.id).where(ProductChunk.product_id.in_(product_ids))).all())
            preexisting = [i for i in affected_product_ids if i in before["products"]]
            if preexisting:
                chunk_ids.extend(
                    clean.scalars(
                        select(ProductChunk.id).where(
                            ProductChunk.product_id.in_(preexisting),
                            ProductChunk.id.notin_(before["chunks"] or {0}),
                        )
                    ).all()
                )
            chunk_ids = [i for i in set(chunk_ids) if i not in before["chunks"]]

            if chunk_ids:
                clean.execute(delete(ProductChunk).where(ProductChunk.id.in_(chunk_ids)))
            if offer_ids:
                clean.execute(delete(ProductOffer).where(ProductOffer.id.in_(offer_ids)))
            clean.execute(delete(ShopTask).where(ShopTask.job_id == job_id))
            clean.execute(delete(ScrapeJob).where(ScrapeJob.id == job_id))
            clean.execute(delete(Shop).where(Shop.id == shop_id))
            clean.execute(delete(User).where(User.id == user_id))
            if product_ids:
                still_referenced = set(
                    clean.scalars(select(ProductOffer.product_id).where(ProductOffer.product_id.in_(product_ids))).all()
                )
                safe_products = [i for i in product_ids if i not in still_referenced]
                if safe_products:
                    remaining_chunks = set(
                        clean.scalars(select(ProductChunk.product_id).where(ProductChunk.product_id.in_(safe_products))).all()
                    )
                    safe_products = [i for i in safe_products if i not in remaining_chunks]
                    if safe_products:
                        clean.execute(delete(Product).where(Product.id.in_(safe_products)))
            if made_category:
                still_used = clean.scalar(select(Product.id).where(Product.category_id == category_id).limit(1))
                if still_used is None:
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


def test_ws_fixture_refuses_non_test_database(monkeypatch):
    """Guardrail: WS committed fixtures must never target the dev DB."""
    from app.core.config import settings
    from tests.conftest import _ws_test_database_url

    monkeypatch.delenv("WS_TEST_DATABASE_URL", raising=False)

    # Dev DB configured -> a *_test database next to it, on any host/port.
    for port in (5432, 5433):
        monkeypatch.setattr(
            settings, "database_url", f"postgresql+psycopg://u:p@localhost:{port}/buyright"
        )
        url = _ws_test_database_url()
        assert url.endswith(f":{port}/buyright_test")

    # A configured *_test name is kept as it is.
    monkeypatch.setattr(settings, "database_url", "postgresql+psycopg://u:p@localhost:5432/x_test")
    assert _ws_test_database_url().endswith("/x_test")

    # An explicit override must end in _test.
    monkeypatch.setenv("WS_TEST_DATABASE_URL", "postgresql+psycopg://u:p@db:5432/other_test")
    assert _ws_test_database_url().endswith("/other_test")
    monkeypatch.setenv("WS_TEST_DATABASE_URL", "postgresql+psycopg://u:p@db:5432/buyright")
    with pytest.raises(RuntimeError):
        _ws_test_database_url()


def test_ws_cleanup_preserves_preexisting_products_and_offers(ws_sessionmaker, live, monkeypatch):
    """A scan may upsert an existing product/offer; cleanup must not delete preexisting data."""
    import time

    import app.routers.jobs as jobs_router
    import app.services.scan_runner as scan_runner
    from app.models.catalog import ProductChunk
    from tests.conftest import _snapshot_ids, _ws_cleanup, ws_test_database_name

    monkeypatch.setattr(jobs_router, "SessionLocal", ws_sessionmaker)
    monkeypatch.setattr(scan_runner, "SessionLocal", ws_sessionmaker)

    suffix = str(int(time.time() * 1000))

    # Preexisting data (must survive cleanup).
    with ws_sessionmaker() as setup:
        dbname = setup.execute(__import__("sqlalchemy").text("select current_database()")).scalar_one()
        assert dbname == ws_test_database_name()
        category = setup.scalar(select(Category).where(Category.name == "Laptops"))
        made_category = False
        if category is None:
            category = Category(name="Laptops")
            setup.add(category)
            setup.flush()
            made_category = True
        pre_shop = Shop(name="Pre", slug=f"pre-{suffix}", base_url=f"https://pre-{suffix}.test", domain=f"pre-{suffix}.test")
        pre_user = User(email=f"pre-{suffix}@example.com", password_hash="x")
        setup.add_all([pre_shop, pre_user])
        setup.flush()
        pre_product = Product(
            catalog_key=f"pre-key-{suffix}",
            name="Preexisting Product",
            brand="Acme",
            description="old",
            category_id=category.id,
            specifications={"ram": "8 GB"},
        )
        setup.add(pre_product)
        setup.flush()
        pre_offer = ProductOffer(
            shop_id=pre_shop.id,
            product_id=pre_product.id,
            external_id=f"pre-off-{suffix}",
            price=Decimal("10.00"),
            product_url=f"https://pre-{suffix}.test/old",
            availability="in_stock",
        )
        setup.add(pre_offer)
        setup.commit()
        pre = {
            "shop": pre_shop.id,
            "user": pre_user.id,
            "category": category.id,
            "made_category": made_category,
            "product": pre_product.id,
            "offer": pre_offer.id,
            "product_name": pre_product.name,
            "offer_price": str(pre_offer.price),
        }

    created = {"users": [], "shops": [], "categories": [], "jobs": []}
    job_id = None
    # Test-created job/shop context and cleanup snapshot (after preexisting rows exist).
    with ws_sessionmaker() as db:
        before = _snapshot_ids(db)
        scan_shop = Shop(name="Scan", slug=f"scan-{suffix}", base_url=f"https://scan-{suffix}.test", domain=f"scan-{suffix}.test")
        scan_user = User(email=f"scan-{suffix}@example.com", password_hash="x")
        db.add_all([scan_shop, scan_user])
        db.flush()
        job = ScrapeJob(user_id=scan_user.id, status=JobStatus.RUNNING)
        db.add(job)
        db.flush()
        db.add(ShopTask(job_id=job.id, shop_id=scan_shop.id, status=ShopTaskStatus.PENDING))
        db.commit()
        created = {"users": [scan_user.id], "shops": [scan_shop.id], "categories": [], "jobs": [job.id]}
        scan_shop_slug = scan_shop.slug
        job_id = job.id

    class UpsertAdapter:
        def __init__(self, slug, options):
            self.slug = slug

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def products(self):
            return [
                CatalogProduct(f"pre-key-{suffix}", "UPDATED NAME", "Acme", "new", "Laptops", {"ram": "8 GB"}),
                CatalogProduct(f"new-key-{suffix}", "New Product", "Acme", "new2", "Laptops", {"ram": "16 GB"}),
            ]

        def offers(self):
            return [
                # updates preexisting product but creates a NEW offer row for scan shop
                CatalogOffer(f"pre-key-{suffix}", scan_shop_slug, f"scan-off-{suffix}", Decimal("20.00"), f"https://scan-{suffix}.test/p1", "in_stock"),
                CatalogOffer(f"new-key-{suffix}", scan_shop_slug, f"scan-off2-{suffix}", Decimal("30.00"), f"https://scan-{suffix}.test/p2", "in_stock"),
            ]

    try:
        run_scan_job(job_id, adapter_factory=lambda slug, o: UpsertAdapter(slug, o))

        with ws_sessionmaker() as check:
            # preexisting product still exists (was upserted)
            pre_product = check.get(Product, pre["product"])
            assert pre_product is not None
            assert pre_product.name == "UPDATED NAME"
            # preexisting offer still exists and unchanged
            pre_offer = check.get(ProductOffer, pre["offer"])
            assert pre_offer is not None
            assert pre_offer.external_id == f"pre-off-{suffix}"
            # scan created offer for preexisting product + new product/offer
            scan_offers = list(check.scalars(select(ProductOffer).where(ProductOffer.shop_id == created["shops"][0])).all())
            assert len(scan_offers) == 2
            assert {o.external_id for o in scan_offers} == {f"scan-off-{suffix}", f"scan-off2-{suffix}"}

        # Cleanup only test-created rows
        with ws_sessionmaker() as clean:
            _ws_cleanup(clean, created, before)

        with ws_sessionmaker() as verify:
            # preexisting rows preserved
            assert verify.get(Product, pre["product"]) is not None
            assert verify.get(ProductOffer, pre["offer"]) is not None
            assert verify.get(Shop, pre["shop"]) is not None
            assert verify.get(User, pre["user"]) is not None
            # test-created rows removed
            assert verify.get(ScrapeJob, job_id) is None
            assert verify.get(Shop, created["shops"][0]) is None
            assert verify.get(User, created["users"][0]) is None
            assert list(verify.scalars(select(ProductOffer).where(ProductOffer.shop_id == created["shops"][0])).all()) == []
            # new product created by scan (not preexisting) should be removed
            new_prod = verify.scalar(select(Product).where(Product.catalog_key == f"new-key-{suffix}"))
            assert new_prod is None
            # preexisting product's preexisting offer remains; scan-created offer on it removed
            remaining_for_pre = list(verify.scalars(select(ProductOffer).where(ProductOffer.product_id == pre["product"])).all())
            assert [o.id for o in remaining_for_pre] == [pre["offer"]]
    finally:
        # Manual cleanup of preexisting rows we created for this test.
        with ws_sessionmaker() as clean:
            from app.models.catalog import ProductChunk

            scan_shop_ids = [sid for sid in created.get("shops", []) if sid is not None]
            scan_external_ids = [f"scan-off-{suffix}", f"scan-off2-{suffix}"]

            # 1) Scan-created offers first (they may reference the preexisting product).
            if scan_shop_ids:
                clean.execute(
                    __import__("sqlalchemy").delete(ProductOffer).where(
                        ProductOffer.shop_id.in_(scan_shop_ids),
                        ProductOffer.external_id.in_(scan_external_ids),
                    )
                )

            # 2) Preexisting offer created by this test.
            clean.execute(__import__("sqlalchemy").delete(ProductOffer).where(ProductOffer.id == pre["offer"]))

            # 3) Preexisting product chunks then preexisting product (created by this test).
            clean.execute(__import__("sqlalchemy").delete(ProductChunk).where(ProductChunk.product_id == pre["product"]))
            clean.execute(__import__("sqlalchemy").delete(Product).where(Product.id == pre["product"]))

            # 4) New product created by scan (if still present): chunks, remaining offers, product.
            new_prod = clean.scalar(select(Product).where(Product.catalog_key == f"new-key-{suffix}"))
            if new_prod is not None:
                clean.execute(__import__("sqlalchemy").delete(ProductChunk).where(ProductChunk.product_id == new_prod.id))
                clean.execute(__import__("sqlalchemy").delete(ProductOffer).where(ProductOffer.product_id == new_prod.id))
                clean.execute(__import__("sqlalchemy").delete(Product).where(Product.id == new_prod.id))

            # 5) Test-created tasks/jobs/shops/users/category (FK-compatible order).
            if job_id is not None:
                clean.execute(__import__("sqlalchemy").delete(ShopTask).where(ShopTask.job_id == job_id))
                clean.execute(__import__("sqlalchemy").delete(ScrapeJob).where(ScrapeJob.id == job_id))
            for sid in created.get("shops", []):
                clean.execute(__import__("sqlalchemy").delete(ShopTask).where(ShopTask.shop_id == sid))
                clean.execute(__import__("sqlalchemy").delete(Shop).where(Shop.id == sid))
            for uid in created.get("users", []):
                clean.execute(__import__("sqlalchemy").delete(User).where(User.id == uid))
            clean.execute(__import__("sqlalchemy").delete(Shop).where(Shop.id == pre["shop"]))
            clean.execute(__import__("sqlalchemy").delete(User).where(User.id == pre["user"]))
            if pre["made_category"]:
                still_used = clean.scalar(select(Product.id).where(Product.category_id == pre["category"]).limit(1))
                if still_used is None:
                    clean.execute(__import__("sqlalchemy").delete(Category).where(Category.id == pre["category"]))
            clean.commit()
