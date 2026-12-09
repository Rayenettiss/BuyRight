"""Delete account (M7-06): the user and every row they own go; shared data stays."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, insert, select, text

import app.models  # noqa: F401
from app.core.db import Base
from app.core.security import create_access_token, create_refresh_token, hash_password
from app.models.catalog import Product, ProductOffer, Shop
from app.models.enums import ShopReader, WalletOperationType
from app.models.jobs import ScrapeJob, ShopTask
from app.models.notification import Notification, NotificationType
from app.models.profile import (
    Budget,
    Category,
    FixedExpense,
    Income,
    Instalment,
    PastPurchase,
    WantedProduct,
    user_categories,
    user_shops,
)
from app.models.search import SearchHistory, SearchResult
from app.models.user import User
from app.models.wallet import PaydayDeposit, WalletTransaction
from app.models.wishlist import WishlistItem

URL = "/api/v1/auth/delete-account"
PASSWORD = "Right-pass-2026!"


def _auth(user: User) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def _add_rows(db, user: User, tag: str, catalog: dict) -> None:
    """One row in every table that belongs to the user."""
    db.add(Income(user_id=user.id, label=f"{tag} salary", amount=Decimal("800")))
    db.add(Budget(user_id=user.id, starting_balance=Decimal("100"), payday_day=27))
    db.add(FixedExpense(user_id=user.id, label=f"{tag} rent", amount=Decimal("200")))
    instalment = Instalment(
        user_id=user.id,
        label=f"{tag} sofa",
        monthly_amount=Decimal("50"),
        debit_day=5,
        months_count=6,
        start_date=date(2026, 1, 5),
    )
    db.add(instalment)
    db.add(WantedProduct(user_id=user.id, label=f"{tag} phone", category_id=catalog["category"].id))
    db.add(PastPurchase(user_id=user.id, label=f"{tag} tv", category_id=catalog["category"].id))
    db.execute(insert(user_categories).values(user_id=user.id, category_id=catalog["category"].id))
    db.execute(insert(user_shops).values(user_id=user.id, shop_id=catalog["shop"].id))
    db.flush()
    transaction = WalletTransaction(
        user_id=user.id,
        kind=WalletOperationType.EXPENSE,
        label=f"{tag} shoes",
        amount=Decimal("30"),
        instalment_id=instalment.id,
        occurred_on=date(2026, 12, 1),
    )
    db.add(transaction)
    db.flush()
    db.add(
        PaydayDeposit(
            user_id=user.id,
            year=2026,
            month=12,
            payday_amount=Decimal("800"),
            savings_deducted=Decimal("0"),
            instalments_deducted=Decimal("50"),
            fixed_expenses_deducted=Decimal("200"),
            net_amount=Decimal("550"),
            occurred_on=date(2026, 12, 1),
            wallet_transaction_id=transaction.id,
        )
    )
    db.add(WishlistItem(user_id=user.id, product_id=catalog["product"].id, saved_price=Decimal("10")))
    db.add(
        Notification(
            user_id=user.id,
            type=NotificationType.PAYDAY,
            title="Salary added to your wallet",
            body="550 DT was added to your wallet on 01 December.",
            dedupe_key="payday:2026-12",
        )
    )
    search = SearchHistory(user_id=user.id, query=f"{tag} phone", label=f"{tag} phone")
    db.add(search)
    db.flush()
    db.add(SearchResult(search_id=search.id, product_id=catalog["product"].id, rank=1))
    job = ScrapeJob(user_id=user.id, search_id=search.id)
    db.add(job)
    db.flush()
    db.add(ShopTask(job_id=job.id, shop_id=catalog["shop"].id))
    db.flush()


@pytest.fixture
def catalog(db):
    category = Category(name="M706 Phones")
    shop = Shop(name="M706 Shop", slug="m706", base_url="https://m706.test", domain="m706.test")
    db.add_all([category, shop])
    db.flush()
    product = Product(catalog_key="m706-phone", name="M706 phone", category_id=category.id)
    db.add(product)
    db.flush()
    db.add(
        ProductOffer(
            product_id=product.id,
            shop_id=shop.id,
            external_id="m706-phone",
            price=Decimal("100"),
            product_url="https://m706.test/phone",
        )
    )
    db.flush()
    return {"category": category, "shop": shop, "product": product}


@pytest.fixture
def full_user(db, catalog) -> User:
    user = User(email="m706-full@example.com", password_hash=hash_password(PASSWORD))
    db.add(user)
    db.flush()
    _add_rows(db, user, "full", catalog)
    return user


@pytest.fixture
def other(db, catalog) -> User:
    user = User(email="m706-other@example.com", password_hash=hash_password(PASSWORD))
    db.add(user)
    db.flush()
    _add_rows(db, user, "other", catalog)
    return user


@pytest.fixture
def google_user(db, catalog) -> User:
    user = User(email="m706-google@example.com", password_hash=None, google_id="g-706")
    db.add(user)
    db.flush()
    _add_rows(db, user, "google", catalog)
    return user


def _user_tables():
    return [t for t in Base.metadata.sorted_tables if "user_id" in t.c]


def _count(db, table, user_id: int) -> int:
    return db.scalar(select(func.count()).select_from(table).where(table.c.user_id == user_id))


def _counts(db, user_id: int) -> dict[str, int]:
    return {t.name: _count(db, t, user_id) for t in _user_tables()}


def test_every_user_table_is_covered(db, full_user):
    """A new table with a user_id must get a row in the fixture (and so be tested)."""
    counts = _counts(db, full_user.id)
    assert counts, "no user table found"
    empty = [name for name, n in counts.items() if n == 0]
    assert not empty, f"extend _add_rows with a row for: {empty}"


def test_delete_account_removes_every_row_of_the_user(client, db, full_user, other, catalog):
    search_ids = list(db.scalars(select(SearchHistory.id).where(SearchHistory.user_id == full_user.id)))
    job_ids = list(db.scalars(select(ScrapeJob.id).where(ScrapeJob.user_id == full_user.id)))
    other_before = _counts(db, other.id)
    other_results = db.scalar(select(func.count()).select_from(SearchResult).where(
        SearchResult.search_id.in_(select(SearchHistory.id).where(SearchHistory.user_id == other.id))
    ))
    user_id = full_user.id

    response = client.post(URL, json={"password": PASSWORD}, headers=_auth(full_user))

    assert response.status_code == 204
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(User).where(User.id == user_id)) == 0
    for table in _user_tables():
        assert _count(db, table, user_id) == 0, table.name
    assert db.scalar(
        select(func.count()).select_from(SearchResult).where(SearchResult.search_id.in_(search_ids))
    ) == 0
    assert db.scalar(
        select(func.count()).select_from(ShopTask).where(ShopTask.job_id.in_(job_ids))
    ) == 0
    # The other user is untouched
    assert _counts(db, other.id) == other_before
    assert db.scalar(select(func.count()).select_from(SearchResult).where(
        SearchResult.search_id.in_(select(SearchHistory.id).where(SearchHistory.user_id == other.id))
    )) == other_results
    # Shared data stays
    assert db.get(Product, catalog["product"].id) is not None
    assert db.get(Shop, catalog["shop"].id) is not None
    assert db.get(Category, catalog["category"].id) is not None
    assert db.scalar(
        select(func.count()).select_from(ProductOffer).where(ProductOffer.product_id == catalog["product"].id)
    ) == 1


def test_a_shop_added_by_the_user_stays(client, db, full_user):
    shop = Shop(
        name="M706 Linked",
        slug="m706-linked",
        base_url="https://linked.m706.test",
        domain="linked.m706.test",
        reader=ShopReader.WEB_CATALOG,
        added_by_user_id=full_user.id,
    )
    db.add(shop)
    db.flush()

    response = client.post(URL, json={"password": PASSWORD}, headers=_auth(full_user))

    assert response.status_code == 204
    db.expire_all()
    kept = db.get(Shop, shop.id)
    assert kept is not None
    assert kept.added_by_user_id is None


FAILURES = [
    ("password", {"password": "Wrong-pass-2026!"}, "INVALID_PASSWORD"),
    ("password", {}, "INVALID_PASSWORD"),
    ("password", {"confirmation": "DELETE"}, "INVALID_PASSWORD"),
    ("google", {}, "CONFIRMATION_REQUIRED"),
    ("google", {"confirmation": "delete"}, "CONFIRMATION_REQUIRED"),
    ("google", {"password": PASSWORD}, "CONFIRMATION_REQUIRED"),
]


@pytest.mark.parametrize(("kind", "body", "code"), FAILURES)
def test_wrong_or_missing_secret_is_refused_and_nothing_is_deleted(
    client, db, full_user, google_user, kind, body, code
):
    user = full_user if kind == "password" else google_user
    before = _counts(db, user.id)

    response = client.post(URL, json=body, headers=_auth(user))

    assert response.status_code == 400
    assert response.json()["error"]["code"] == code
    db.expire_all()
    assert db.get(User, user.id) is not None
    assert _counts(db, user.id) == before


@pytest.mark.parametrize("confirmation", ["DELETE", "  DELETE "])
def test_google_only_account_is_deleted_with_the_typed_word(client, db, google_user, confirmation):
    user_id = google_user.id

    response = client.post(URL, json={"confirmation": confirmation}, headers=_auth(google_user))

    assert response.status_code == 204
    db.expire_all()
    assert db.get(User, user_id) is None
    assert all(_count(db, t, user_id) == 0 for t in _user_tables())


def test_no_token_is_unauthorised(client, full_user):
    assert client.post(URL, json={"password": PASSWORD}).status_code == 401


def test_unknown_field_is_rejected(client, full_user):
    response = client.post(URL, json={"password": PASSWORD, "x": 1}, headers=_auth(full_user))
    assert response.status_code == 422


def test_tokens_stop_working_after_delete(client, full_user):
    access = {"Authorization": f"Bearer {create_access_token(full_user.id)}"}
    refresh = create_refresh_token(full_user.id)
    assert client.post(URL, json={"password": PASSWORD}, headers=access).status_code == 204

    me = client.get("/api/v1/auth/me", headers=access)
    assert me.status_code == 401
    assert me.json()["error"]["code"] == "INVALID_TOKEN"
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401


def test_me_reports_has_password(client, full_user, google_user):
    with_password = client.get("/api/v1/auth/me", headers=_auth(full_user)).json()
    google_only = client.get("/api/v1/auth/me", headers=_auth(google_user)).json()

    assert with_password["has_password"] is True
    assert google_only["has_password"] is False
    assert "password_hash" not in with_password
    assert "password_hash" not in google_only


def test_delete_is_rate_limited(client, full_user, rate_limit_on):
    headers = _auth(full_user)
    for _ in range(5):
        assert client.post(URL, json={"password": "wrong-pass-123"}, headers=headers).status_code == 400
    assert client.post(URL, json={"password": "wrong-pass-123"}, headers=headers).status_code == 429


def test_a_scan_that_outlives_its_user_ends_quietly(db, full_user, catalog):
    """Deleting the account while a scan runs must not crash the background thread."""
    from app.services import scan_runner

    job_id = db.scalar(select(ScrapeJob.id).where(ScrapeJob.user_id == full_user.id))
    db.execute(text("DELETE FROM users WHERE id = :id"), {"id": full_user.id})
    db.expire_all()

    scan_runner.run_scan_job(job_id, session=db)  # job is gone: returns, no error
