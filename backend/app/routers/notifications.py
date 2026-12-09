"""Notification endpoints (M7-03).

GET  /api/v1/notifications               latest notices (checks the wishlist first)
GET  /api/v1/notifications/unread-count  what the bell polls (checks the wishlist first)
POST /api/v1/notifications/read-all      mark every notice read
GET  /api/v1/notifications/settings      the three switches
PUT  /api/v1/notifications/settings      change them
POST /api/v1/notifications/{id}/read     mark one notice read
"""

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notifications import (
    NotificationPage,
    NotificationRead,
    NotificationSettings,
    UnreadCount,
)
from app.services import notifications as service

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


def _read(n: Notification) -> NotificationRead:
    return NotificationRead(
        id=n.id,
        type=n.type,
        title=n.title,
        body=n.body,
        product_id=n.product_id,
        link=n.link,
        read=n.read_at is not None,
        created_at=n.created_at,
    )


@router.get("", response_model=NotificationPage)
def list_notifications(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=50),
    unread_only: bool = Query(False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> NotificationPage:
    service.check_wishlist(db, user)
    items, total, unread = service.list_notifications(
        db, user, page=page, page_size=page_size, unread_only=unread_only
    )
    return NotificationPage(
        items=[_read(n) for n in items],
        total=total,
        unread_count=unread,
        page=page,
        page_size=page_size,
    )


@router.get("/unread-count", response_model=UnreadCount)
def get_unread_count(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> UnreadCount:
    service.check_wishlist(db, user)
    return UnreadCount(unread_count=service.unread_count(db, user))


@router.post("/read-all", response_model=UnreadCount)
def read_all(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> UnreadCount:
    return UnreadCount(unread_count=service.mark_all_read(db, user))


@router.get("/settings", response_model=NotificationSettings)
def get_settings(user: User = Depends(get_current_user)) -> NotificationSettings:
    return NotificationSettings(**service.get_settings(user))


@router.put("/settings", response_model=NotificationSettings)
def put_settings(
    body: NotificationSettings,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> NotificationSettings:
    return NotificationSettings(
        **service.update_settings(
            db,
            user,
            price_drop=body.price_drop,
            back_in_stock=body.back_in_stock,
            payday=body.payday,
        )
    )


@router.post("/{notification_id}/read", response_model=NotificationRead)
def read_one(
    notification_id: int = Path(..., ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> NotificationRead:
    return _read(service.mark_read(db, user, notification_id))
