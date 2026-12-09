"""Notification schemas (M7-03)."""

from datetime import datetime

from pydantic import BaseModel

from app.models.notification import NotificationType


class NotificationRead(BaseModel):
    id: int
    type: NotificationType
    title: str
    body: str
    product_id: int | None
    link: str | None
    read: bool
    created_at: datetime


class NotificationPage(BaseModel):
    items: list[NotificationRead]
    total: int
    unread_count: int
    page: int
    page_size: int


class UnreadCount(BaseModel):
    unread_count: int


class NotificationSettings(BaseModel):
    price_drop: bool
    back_in_stock: bool
    payday: bool
