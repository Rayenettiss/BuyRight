import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.core import safe_http
from app.core.config import settings
from app.core.db import Base, engine, get_db
from app.core.rate_limit import limiter
from app.main import app
from app.models.catalog import Shop
from app.models.profile import Category
from app.routers.offers import get_offer_checker
from app.services import products as products_service


@pytest.fixture(scope="session")
def _schema() -> Generator[None, None, None]:
    """Real Postgres schema, built from the models (CI never runs alembic)."""
    Base.metadata.create_all(engine)
    yield


@pytest.fixture
def db(_schema: None) -> Generator[Session, None, None]:
    """One transaction per test, rolled back at the end. Commits become savepoints."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(
        bind=connection,
        autoflush=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture
def client(db: Session) -> Generator[TestClient, None, None]:
    app.dependency_overrides[get_db] = lambda: db
    # No shop page is ever read from a test: no checker means "unchecked".
    app.dependency_overrides[get_offer_checker] = lambda: lambda shop: None
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_offer_checker, None)


@pytest.fixture(autouse=True)
def _rate_limit_off_by_default(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Most tests hit register/login many times: limiter off and empty by default.

    Rate-limit tests switch it on with the `rate_limit_on` fixture.
    """
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture(autouse=True)
def _scan_never_reads_live_shops(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach the real shops: the scan only uses the saved products."""
    monkeypatch.setattr(settings, "scan_mode", "catalog")


@pytest.fixture(autouse=True)
def _scan_never_loads_the_embedding_model(monkeypatch: pytest.MonkeyPatch) -> None:
    """A scan indexes what it reads; tests pass their own embedder and Qdrant."""
    monkeypatch.setattr("app.services.scan_runner.get_embedder", lambda: None)
    monkeypatch.setattr("app.main.get_embedder", lambda: None)  # the startup warm-up
    monkeypatch.setattr("app.services.shop_link.get_embedder", lambda: None)


@pytest.fixture(autouse=True)
def _no_real_dns_or_shop_http(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shops added by link: no test resolves a name or opens a connection.

    Tests that need DNS or HTTP inject a ShopLinkChecker or patch these again."""

    def no_dns(host: str) -> list[str]:
        raise safe_http.HostNotFoundError("no DNS in tests")

    def no_network():
        raise RuntimeError("no network in tests")

    monkeypatch.setattr("app.core.safe_http.resolve_host", no_dns)
    monkeypatch.setattr("app.core.safe_http.default_inner_transport", no_network)


@pytest.fixture
def rate_limit_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_enabled", True)


@pytest.fixture
def google_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "google_client_id", "test-client-id")
    monkeypatch.setattr(settings, "google_client_secret", "test-client-secret")
    monkeypatch.setattr(settings, "frontend_url", "http://frontend.test")


@pytest.fixture
def sent_emails(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture every email instead of sending it (SMTP is never touched)."""
    sent: list[dict] = []

    def fake_send_email(to: str, subject: str, text: str) -> None:
        sent.append({"to": to, "subject": subject, "text": text})

    monkeypatch.setattr("app.services.email.send_email", fake_send_email)
    return sent


@pytest.fixture
def whole_catalog_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every user's list covers every category and every active shop.

    For tests about something other than the user's scope (scores, budget,
    live scans): their users never picked categories or shops, and the
    personal list would otherwise be empty. The scope itself is tested in
    test_products.py.
    """
    monkeypatch.setattr(
        products_service,
        "selected_shop_ids",
        lambda db, user: set(db.scalars(select(Shop.id).where(Shop.is_active.is_(True)))),
    )
    monkeypatch.setattr(
        products_service,
        "selected_category_ids",
        lambda db, user: set(db.scalars(select(Category.id))),
    )


# ---------------------------------------------------------------------------
# WebSocket tests: real committed data on dedicated buyright_test DB only.
# Ordinary tests must keep using the transactional `db` fixture above.
# ---------------------------------------------------------------------------

def _ws_test_database_url() -> str:
    """A dedicated *_test database next to the configured one (never the dev DB)."""
    override = os.environ.get("WS_TEST_DATABASE_URL")
    url = make_url(override or settings.database_url)
    name = url.database or ""
    if not override and not name.endswith("_test"):
        url = url.set(database=f"{name}_test")
    if not (url.database or "").endswith("_test"):
        raise RuntimeError("WS test DB guard: the WebSocket test database name must end with _test")
    return url.render_as_string(hide_password=False)


def ws_test_database_name() -> str:
    return make_url(_ws_test_database_url()).database or ""


@pytest.fixture(scope="session")
def ws_engine():
    test_url = _ws_test_database_url()
    ws_engine = create_engine(test_url, pool_pre_ping=True)
    try:
        with ws_engine.connect() as conn:
            current = conn.execute(text("select current_database()")).scalar_one()
            if current != make_url(test_url).database:
                raise RuntimeError("WS test DB guard: connected to unexpected database")
        # Schema only on the dedicated test DB: rebuilt so it always matches the models.
        Base.metadata.drop_all(ws_engine)
        Base.metadata.create_all(ws_engine)
        yield ws_engine
    finally:
        ws_engine.dispose()


@pytest.fixture(scope="session")
def ws_sessionmaker(ws_engine):
    return sessionmaker(bind=ws_engine, autoflush=False, expire_on_commit=False)


def _snapshot_ids(session: Session) -> dict[str, set[int]]:
    """IDs present before a WS test; used to avoid deleting preexisting rows."""
    from app.models.catalog import Product, ProductChunk, ProductOffer, Shop
    from app.models.jobs import ScrapeJob, ShopTask
    from app.models.profile import Category
    from app.models.user import User

    return {
        "products": set(session.scalars(select(Product.id)).all()),
        "offers": set(session.scalars(select(ProductOffer.id)).all()),
        "chunks": set(session.scalars(select(ProductChunk.id)).all()),
        "jobs": set(session.scalars(select(ScrapeJob.id)).all()),
        "tasks": set(session.scalars(select(ShopTask.id)).all()),
        "shops": set(session.scalars(select(Shop.id)).all()),
        "users": set(session.scalars(select(User.id)).all()),
        "categories": set(session.scalars(select(Category.id)).all()),
    }


def _ws_cleanup(session: Session, created: dict[str, list[int]], before: dict[str, set[int]]) -> None:
    """Delete only rows created by a WS test (children before parents).

    Never deletes preexisting rows: products/offers/chunks may have been updated by a
    scan (upsert) and must be preserved. Only rows whose IDs did not exist before the
    test are removed.
    """
    from app.models.catalog import Product, ProductChunk, ProductOffer, Shop
    from app.models.jobs import ScrapeJob, ShopTask
    from app.models.profile import Category
    from app.models.user import User

    job_ids = [i for i in created.get("jobs", []) if i not in before.get("jobs", set())]
    shop_ids = [i for i in created.get("shops", []) if i not in before.get("shops", set())]
    user_ids = [i for i in created.get("users", []) if i not in before.get("users", set())]
    category_ids = [i for i in created.get("categories", []) if i not in before.get("categories", set())]

    candidate_offer_ids: set[int] = set()
    if job_ids:
        candidate_offer_ids.update(
            session.scalars(
                select(ProductOffer.id)
                .join(ShopTask, ShopTask.shop_id == ProductOffer.shop_id)
                .where(ShopTask.job_id.in_(job_ids))
            ).all()
        )
    if shop_ids:
        candidate_offer_ids.update(
            session.scalars(select(ProductOffer.id).where(ProductOffer.shop_id.in_(shop_ids))).all()
        )
    offer_ids_to_delete = [i for i in candidate_offer_ids if i not in before.get("offers", set())]

    affected_product_ids: set[int] = set()
    if offer_ids_to_delete:
        affected_product_ids.update(
            session.scalars(select(ProductOffer.product_id).where(ProductOffer.id.in_(offer_ids_to_delete))).all()
        )
    if job_ids:
        affected_product_ids.update(
            session.scalars(
                select(Product.id)
                .join(ProductOffer, ProductOffer.product_id == Product.id)
                .join(ShopTask, ShopTask.shop_id == ProductOffer.shop_id)
                .where(ShopTask.job_id.in_(job_ids))
            ).all()
        )
    if shop_ids:
        affected_product_ids.update(
            session.scalars(
                select(Product.id)
                .join(ProductOffer, ProductOffer.product_id == Product.id)
                .where(ProductOffer.shop_id.in_(shop_ids))
            ).all()
        )

    product_ids_to_delete = [i for i in affected_product_ids if i not in before.get("products", set())]

    chunk_ids_to_delete: set[int] = set()
    if product_ids_to_delete:
        chunk_ids_to_delete.update(
            session.scalars(select(ProductChunk.id).where(ProductChunk.product_id.in_(product_ids_to_delete))).all()
        )
    preexisting_affected = [i for i in affected_product_ids if i in before.get("products", set())]
    if preexisting_affected:
        chunk_ids_to_delete.update(
            session.scalars(
                select(ProductChunk.id).where(
                    ProductChunk.product_id.in_(preexisting_affected),
                    ProductChunk.id.notin_(before.get("chunks", set()) or {0}),
                )
            ).all()
        )
    chunk_ids_to_delete = {i for i in chunk_ids_to_delete if i not in before.get("chunks", set())}

    if chunk_ids_to_delete:
        session.execute(delete(ProductChunk).where(ProductChunk.id.in_(list(chunk_ids_to_delete))))
    if offer_ids_to_delete:
        session.execute(delete(ProductOffer).where(ProductOffer.id.in_(offer_ids_to_delete)))
    if job_ids:
        session.execute(delete(ShopTask).where(ShopTask.job_id.in_(job_ids)))
        session.execute(delete(ScrapeJob).where(ScrapeJob.id.in_(job_ids)))
    if shop_ids:
        session.execute(
            delete(ProductOffer).where(
                ProductOffer.shop_id.in_(shop_ids),
                ProductOffer.id.notin_(before.get("offers", set()) or {0}),
            )
        )
        session.execute(delete(ShopTask).where(ShopTask.shop_id.in_(shop_ids)))
        session.execute(delete(Shop).where(Shop.id.in_(shop_ids)))
    if product_ids_to_delete:
        still_referenced = set(
            session.scalars(select(ProductOffer.product_id).where(ProductOffer.product_id.in_(product_ids_to_delete))).all()
        )
        safe_products = [i for i in product_ids_to_delete if i not in still_referenced]
        if safe_products:
            remaining_chunks = set(
                session.scalars(select(ProductChunk.product_id).where(ProductChunk.product_id.in_(safe_products))).all()
            )
            safe_products = [i for i in safe_products if i not in remaining_chunks]
            if safe_products:
                session.execute(delete(Product).where(Product.id.in_(safe_products)))
    if user_ids:
        session.execute(delete(User).where(User.id.in_(user_ids)))
    if category_ids:
        referenced = set(
            session.scalars(select(Product.category_id).where(Product.category_id.in_(category_ids))).all()
        )
        safe_categories = [i for i in category_ids if i not in referenced]
        if safe_categories:
            session.execute(delete(Category).where(Category.id.in_(safe_categories)))
    session.commit()


@pytest.fixture
def ws_db(ws_sessionmaker, ws_engine):
    """Real committed-session DB on buyright_test for WS tests only."""
    session = ws_sessionmaker()
    session.info["created"] = {"users": [], "shops": [], "categories": [], "jobs": []}
    try:
        # Guard again on the actual connection.
        current = session.execute(text("select current_database()")).scalar_one()
        if current != ws_test_database_name():
            raise RuntimeError("WS test DB guard: session connected to unexpected database")
        session.info["snapshot_before"] = _snapshot_ids(session)
        yield session
    finally:
        try:
            _ws_cleanup(session, session.info.get("created", {}), session.info.get("snapshot_before", {}))
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()


@pytest.fixture
def ws_client(ws_db: Session, ws_sessionmaker, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    """HTTP/WS test client wired to buyright_test with independent per-call sessions."""
    app.dependency_overrides[get_db] = lambda: ws_db

    import app.routers.jobs as jobs_router
    import app.services.scan_runner as scan_runner

    # P1.2: every call must create a NEW independent Session (no shared object).
    monkeypatch.setattr(jobs_router, "SessionLocal", ws_sessionmaker)
    monkeypatch.setattr(scan_runner, "SessionLocal", ws_sessionmaker)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.pop(get_db, None)
