"""POST /api/v1/offers/{offer_id}/check: check the shop page before "Go to shop".

The browser holds the token (no cookies), so a plain link cannot go through the
API. The page asks this endpoint first, then opens the shop link unless the
product is gone (rule 28: a removed product is never recommended again).
"""

from fastapi import APIRouter, Depends, Path
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.errors import AppError
from app.models.catalog import ProductOffer
from app.models.user import User
from app.schemas.offers import OfferCheckRead
from app.services import offer_check

router = APIRouter(prefix="/api/v1/offers", tags=["offers"])


def get_offer_checker() -> offer_check.CheckerFactory:
    """The page checker (overridden in tests: no network)."""
    return offer_check.default_checker_factory


@router.post("/{offer_id}/check", response_model=OfferCheckRead)
def check_offer(
    offer_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    _user: User = Depends(get_current_user),
    checker: offer_check.CheckerFactory = Depends(get_offer_checker),
) -> OfferCheckRead:
    offer = db.scalar(
        select(ProductOffer)
        .where(ProductOffer.id == offer_id)
        .options(selectinload(ProductOffer.shop), selectinload(ProductOffer.product))
    )
    if offer is None:
        raise AppError(404, "OFFER_NOT_FOUND", "Offer not found")
    result = offer_check.check_offer(db, offer, factory=checker)
    db.commit()
    return OfferCheckRead(
        status=result.status,
        offer_id=offer.id,
        product_id=offer.product_id,
        product_url=offer.product_url,
        price=offer.price,
        currency=offer.currency,
        availability=offer.availability,
        last_checked_at=offer.last_checked_at,
    )
