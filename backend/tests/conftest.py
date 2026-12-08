from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers every table on Base.metadata)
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
