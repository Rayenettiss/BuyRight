"""In-app notifications (M7-03): price drop, back in stock, payday, switches."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.catalog import Product, ProductOffer, Shop
from app.models.notification import Notification, NotificationType
from app.models.profile import Budget, Category, Income
from app.models.user import User
from app.models.wishlist import WishlistItem
from app.services import notifications as service
from app.services.notifications import wishlist_events

D = Decimal
URL = "/api/v1/notifications"
PD, BIS = NotificationType.PRICE_DROP, NotificationType.BACK_IN_STOCK


@pytest.mark.parametrize(
    ("baseline_price", "baseline_available", "price", "available", "expected"),
    [
        (D("1000"), True, D("990"), True, [PD]),  # 1% = 10, inclusive
        (D("1000"), True, D("991"), True, []),
        (D("100"), True, D("99.5"), True, []),  # the 1 DT minimum
        (D("100"), True, D("99"), True, [PD]),
        (D("100"), False, D("120"), True, [BIS]),
        (D("100"), False, D("80"), True, [BIS, PD]),
        (None, False, D("50"), True, [BIS]),
        (D("100"), True, None, False, []),
        (D("100"), True, D("120"), True, []),
    ],
)
def test_wishlist_events(baseline_price, baseline_available, price, available, expected):
    assert wishlist_events(baseline_price, baseline_available, price, available) == expected


def _user(db, email: str, *, budget: bool = False) -> tuple[User, dict[str, str]]:
    user = User(email=email, password_hash="test-password-hash")
    db.add(user)
    db.flush()
    if budget:
        db.add(Income(user_id=user.id, label="Salary", amount=D("1000")))
        db.add(
            Budget(
                user_id=user.id,
                starting_balance=D("500"),
                payday_day=date.today().day,
                savings=D("0"),
                max_instalment=D("0"),
                created_at=datetime.now(UTC) - timedelta(days=40),
            )
        )
        db.flush()
        db.refresh(user)
    return user, {"Authorization": f"Bearer {create_access_token(user.id)}"}


@pytest.fixture
def catalog(db):
    category = Category(name="M703 Phones")
    shop = Shop(name="M703 Shop", slug="m703", base_url="https://m703.test", domain="m703.test")
    db.add_all([category, shop])
    db.flush()
    product = Product(catalog_key="m703-phone", name="M703 Phone", category_id=category.id)
    db.add(product)
    db.flush()
    offer = ProductOffer(
        product_id=product.id,
        shop_id=shop.id,
        external_id="m703-phone",
        price=D("1000"),
        product_url="https://m703.test/phone",
        availability="in_stock",
    )
    db.add(offer)
    db.flush()
    return {"product": product, "offer": offer}


def _save(client, headers, product_id: int) -> None:
    assert client.post("/api/v1/wishlist", headers=headers, json={"product_id": product_id}).status_code == 201


def _count(client, headers) -> int:
    response = client.get(f"{URL}/unread-count", headers=headers)
    assert response.status_code == 200
    return response.json()["unread_count"]


def _set_offer(db, offer, *, price=None, availability=None) -> None:
    if price is not None:
        offer.price = D(price)
    if availability is not None:
        offer.availability = availability
    db.flush()


def test_needs_authentication(client):
    assert client.get(URL).status_code == 401
    assert client.get(f"{URL}/unread-count").status_code == 401
    assert client.get(f"{URL}/settings").status_code == 401


def test_price_drop_is_notified_once(client, db, catalog):
    user, headers = _user(db, "m703-drop@example.com")
    _save(client, headers, catalog["product"].id)
    assert _count(client, headers) == 0

    _set_offer(db, catalog["offer"], price="900")
    assert _count(client, headers) == 1
    assert _count(client, headers) == 1  # no duplicate

    page = client.get(URL, headers=headers).json()
    assert page["total"] == 1
    assert page["unread_count"] == 1
    [item] = page["items"]
    assert item["type"] == "price_drop"
    assert item["title"] == "Price drop: M703 Phone"
    assert item["body"] == "Now 900 DT at M703 Shop, was 1000 DT."
    assert item["link"] == f"/products/{catalog['product'].id}"
    assert item["product_id"] == catalog["product"].id
    assert item["read"] is False


def test_small_change_is_not_a_price_drop(client, db, catalog):
    _, headers = _user(db, "m703-small@example.com")
    _save(client, headers, catalog["product"].id)

    _set_offer(db, catalog["offer"], price="995")

    assert _count(client, headers) == 0


def test_switch_off_updates_last_seen_without_notifying(client, db, catalog):
    user, headers = _user(db, "m703-off@example.com")
    _save(client, headers, catalog["product"].id)
    assert client.put(
        f"{URL}/settings",
        headers=headers,
        json={"price_drop": False, "back_in_stock": True, "payday": True},
    ).status_code == 200

    _set_offer(db, catalog["offer"], price="800")
    assert _count(client, headers) == 0
    item = db.scalar(select(WishlistItem).where(WishlistItem.user_id == user.id))
    db.refresh(item)
    assert item.last_seen_price == D("800")

    # Switched back on: the old drop is not replayed.
    client.put(
        f"{URL}/settings",
        headers=headers,
        json={"price_drop": True, "back_in_stock": True, "payday": True},
    )
    assert _count(client, headers) == 0

    _set_offer(db, catalog["offer"], price="700")
    assert _count(client, headers) == 1


def test_back_in_stock(client, db, catalog):
    _, headers = _user(db, "m703-stock@example.com")
    _save(client, headers, catalog["product"].id)

    _set_offer(db, catalog["offer"], availability="unavailable")
    assert _count(client, headers) == 0  # baseline is now "not available"

    _set_offer(db, catalog["offer"], availability="in_stock")
    assert _count(client, headers) == 1
    [item] = client.get(URL, headers=headers).json()["items"]
    assert item["type"] == "back_in_stock"
    assert item["title"] == "Back in stock: M703 Phone"
    assert item["body"] == "Available again at M703 Shop for 1000 DT."


def test_back_in_stock_switch(client, db, catalog):
    _, headers = _user(db, "m703-stock-off@example.com")
    _save(client, headers, catalog["product"].id)
    client.put(
        f"{URL}/settings",
        headers=headers,
        json={"price_drop": True, "back_in_stock": False, "payday": True},
    )
    _set_offer(db, catalog["offer"], availability="unavailable")
    _count(client, headers)

    _set_offer(db, catalog["offer"], availability="in_stock")

    assert _count(client, headers) == 0


def test_payday_notice_once(client, db):
    user, headers = _user(db, "m703-pay@example.com", budget=True)

    assert client.get("/api/v1/me/financial-summary", headers=headers).status_code == 200
    assert _count(client, headers) == 1
    client.get("/api/v1/me/financial-summary", headers=headers)
    assert _count(client, headers) == 1

    [item] = client.get(URL, headers=headers).json()["items"]
    assert item["type"] == "payday"
    assert item["title"] == "Salary added to your wallet"
    assert item["link"] == "/wallet"
    assert item["body"].endswith(f"was added to your wallet on {date.today():%d %B}.")


def test_payday_notice_switch_off(client, db):
    user, headers = _user(db, "m703-pay-off@example.com", budget=True)
    user.notify_payday = False
    db.flush()

    client.get("/api/v1/me/financial-summary", headers=headers)

    assert _count(client, headers) == 0


def test_payday_notification_failure_never_breaks_the_deposit(client, db, monkeypatch):
    _, headers = _user(db, "m703-pay-fail@example.com", budget=True)

    def boom(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(service, "notify_payday", boom)

    response = client.get("/api/v1/me/financial-summary", headers=headers)

    assert response.status_code == 200
    assert D(str(response.json()["available"])) > D("500.001")


def test_mark_read_and_read_all(client, db, catalog):
    _, headers = _user(db, "m703-read@example.com")
    _save(client, headers, catalog["product"].id)
    _set_offer(db, catalog["offer"], price="900")
    _count(client, headers)
    _set_offer(db, catalog["offer"], availability="unavailable")
    _count(client, headers)
    _set_offer(db, catalog["offer"], price="500", availability="in_stock")
    assert _count(client, headers) == 2  # price drop, back in stock

    items = client.get(URL, headers=headers).json()["items"]
    one = client.post(f"{URL}/{items[0]['id']}/read", headers=headers)
    assert one.status_code == 200
    assert one.json()["read"] is True
    assert _count(client, headers) == 1

    unread = client.get(URL, headers=headers, params={"unread_only": True}).json()
    assert unread["total"] == 1
    assert all(not i["read"] for i in unread["items"])

    assert client.post(f"{URL}/read-all", headers=headers).json() == {"unread_count": 0}
    assert _count(client, headers) == 0
    assert client.get(URL, headers=headers).json()["total"] == 2


def test_pagination_limits(client, db):
    _, headers = _user(db, "m703-page@example.com")
    assert client.get(URL, headers=headers, params={"page_size": 51}).status_code == 422
    assert client.get(URL, headers=headers, params={"page": 0}).status_code == 422


def test_other_users_notice_is_404_and_untouched(client, db, catalog):
    owner, owner_headers = _user(db, "m703-owner@example.com")
    _, other_headers = _user(db, "m703-other@example.com")
    _save(client, owner_headers, catalog["product"].id)
    _set_offer(db, catalog["offer"], price="900")
    _count(client, owner_headers)
    notice = db.scalar(select(Notification).where(Notification.user_id == owner.id))

    response = client.post(f"{URL}/{notice.id}/read", headers=other_headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOTIFICATION_NOT_FOUND"
    assert client.get(URL, headers=other_headers).json()["total"] == 0
    db.refresh(notice)
    assert notice.read_at is None


def test_settings_round_trip(client, db):
    _, headers = _user(db, "m703-settings@example.com")
    assert client.get(f"{URL}/settings", headers=headers).json() == {
        "price_drop": True,
        "back_in_stock": True,
        "payday": True,
    }

    body = {"price_drop": False, "back_in_stock": True, "payday": False}
    assert client.put(f"{URL}/settings", headers=headers, json=body).json() == body
    assert client.get(f"{URL}/settings", headers=headers).json() == body
