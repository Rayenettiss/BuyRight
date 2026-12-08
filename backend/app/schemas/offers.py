"""Schema of POST /offers/{id}/check (before "Go to shop", M7-04)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.services.offer_check import CheckStatus


class OfferCheckRead(BaseModel):
    # ok: the page is there (price refreshed when found); gone: the shop removed
    # it (the offer is now unavailable); unchecked: not checked this time (robots,
    # the shop's pace, a network error), open the link as usual.
    status: CheckStatus
    offer_id: int
    product_id: int
    product_url: str
    price: Decimal
    currency: str
    availability: str
    last_checked_at: datetime | None
