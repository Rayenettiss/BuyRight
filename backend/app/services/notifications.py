"""In-app notifications (M7-03): price drop, back in stock, payday.

Price drops and restocks are detected on read: the bell asks the API, which compares
every wishlist product with what it saw last time. That covers every writer of prices
(scan threads, offer checks, seeds) without hooking any of them. The wording is a fixed
English template; there is no AI and never a verdict claim.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.core.money import format_dt
from app.models.catalog import Product, ProductOffer
from app.models.notification import Notification, NotificationType
from app.models.user import User
from app.models.wallet import PaydayDeposit
from app.models.wishlist import WishlistItem
from app.services.products import best_offer

log = logging.getLogger(__name__)

PRICE_DROP_MIN = Decimal("1")  # DT
PRICE_DROP_MIN_RATIO = Decimal("0.01")


def wishlist_events(
    baseline_price: Decimal | None,
    baseline_available: bool,
    price: Decimal | None,
    available: bool,
) -> list[NotificationType]:
    """Which notices a change from the baseline to now deserves (pure).

    Back in stock: available now and not available at the baseline.
    Price drop: available, a baseline price, and the price is at least
    max(1 DT, 1% of the baseline) below it (inclusive).
    """
    events: list[NotificationType] = []
    if not available or price is None:
        return events
    if not baseline_available:
        events.append(NotificationType.BACK_IN_STOCK)
    if baseline_price is not None:
        threshold = max(PRICE_DROP_MIN, baseline_price * PRICE_DROP_MIN_RATIO)
        if price <= baseline_price - threshold:
            events.append(NotificationType.PRICE_DROP)
    return events


def _create(
    db: Session,
    user: User,
    *,
    type: NotificationType,
    title: str,
    body: str,
    dedupe_key: str,
    product_id: int | None = None,
    link: str | None = None,
) -> bool:
    """Inserts the notice unless the same event was already notified; True if new."""
    result = db.execute(
        pg_insert(Notification)
        .values(
            user_id=user.id,
            type=type,
            title=title[:120],
            body=body[:300],
            product_id=product_id,
            link=link,
            dedupe_key=dedupe_key[:120],
        )
        .on_conflict_do_nothing(constraint="uq_notifications_user_dedupe")
    )
    return bool(result.rowcount)


def check_wishlist(db: Session, user: User, *, today: date | None = None) -> int:
    """Compares every wishlist product with its last seen state and notifies.

    The baseline is last_seen_* when set, else the saved price. last_seen_* is always
    updated, even when a switch is off, so switching one on later never replays old
    changes. Returns the number of notices created.
    """
    today = today or date.today()
    items = db.scalars(
        select(WishlistItem)
        .where(WishlistItem.user_id == user.id)
        .options(
            selectinload(WishlistItem.product)
            .selectinload(Product.offers)
            .selectinload(ProductOffer.shop)
        )
    ).all()

    created = 0
    for item in items:
        product = item.product
        offer = best_offer(product)
        price = offer.price if offer is not None else None
        available = offer is not None

        if item.last_seen_available is not None:
            baseline_available = item.last_seen_available
            baseline_price = item.last_seen_price
        else:
            baseline_price = item.saved_price
            baseline_available = item.saved_price is not None

        link = f"/products/{product.id}"
        for event in wishlist_events(baseline_price, baseline_available, price, available):
            assert offer is not None and price is not None
            if event is NotificationType.PRICE_DROP and user.notify_price_drop:
                created += _create(
                    db,
                    user,
                    type=event,
                    title=f"Price drop: {product.name}",
                    body=(
                        f"Now {format_dt(price)} DT at {offer.shop.name}, "
                        f"was {format_dt(baseline_price)} DT."
                    ),
                    dedupe_key=f"price_drop:{product.id}:{format_dt(price)}",
                    product_id=product.id,
                    link=link,
                )
            elif event is NotificationType.BACK_IN_STOCK and user.notify_back_in_stock:
                created += _create(
                    db,
                    user,
                    type=event,
                    title=f"Back in stock: {product.name}",
                    body=f"Available again at {offer.shop.name} for {format_dt(price)} DT.",
                    dedupe_key=f"back_in_stock:{product.id}:{today.isoformat()}",
                    product_id=product.id,
                    link=link,
                )

        item.last_seen_price = price
        item.last_seen_available = available

    db.commit()
    return created


def notify_payday(db: Session, user: User, deposit: PaydayDeposit) -> None:
    """A notice when money was really added to the wallet (net > 0)."""
    if not user.notify_payday or deposit.net_amount <= 0:
        return
    _create(
        db,
        user,
        type=NotificationType.PAYDAY,
        title="Salary added to your wallet",
        body=(
            f"{format_dt(deposit.net_amount)} DT was added to your wallet "
            f"on {deposit.occurred_on:%d %B}."
        ),
        dedupe_key=f"payday:{deposit.year}-{deposit.month:02}",
        link="/wallet",
    )
    db.commit()


def list_notifications(
    db: Session, user: User, *, page: int, page_size: int, unread_only: bool
) -> tuple[list[Notification], int, int]:
    """Newest first; returns (items, total matching, unread count)."""
    base = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        base = base.where(Notification.read_at.is_(None))
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    items = db.scalars(
        base.order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    return list(items), total, unread_count(db, user)


def unread_count(db: Session, user: User) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        )
        or 0
    )


def mark_read(db: Session, user: User, notification_id: int) -> Notification:
    notification = db.scalar(
        select(Notification).where(
            Notification.id == notification_id, Notification.user_id == user.id
        )
    )
    if notification is None:
        raise AppError(404, "NOTIFICATION_NOT_FOUND", "Notification not found")
    if notification.read_at is None:
        notification.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(notification)
    return notification


def mark_all_read(db: Session, user: User) -> int:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    db.commit()
    return unread_count(db, user)


def get_settings(user: User) -> dict[str, bool]:
    return {
        "price_drop": user.notify_price_drop,
        "back_in_stock": user.notify_back_in_stock,
        "payday": user.notify_payday,
    }


def update_settings(
    db: Session, user: User, *, price_drop: bool, back_in_stock: bool, payday: bool
) -> dict[str, bool]:
    user.notify_price_drop = price_drop
    user.notify_back_in_stock = back_in_stock
    user.notify_payday = payday
    db.commit()
    db.refresh(user)
    return get_settings(user)
