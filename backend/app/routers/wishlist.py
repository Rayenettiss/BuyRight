"""Wishlist endpoints (M6-06).

GET    /api/v1/wishlist                 saved products with today's verdict
GET    /api/v1/wishlist/ids             saved product ids (hearts on product cards)
POST   /api/v1/wishlist                 save a product ({"product_id": 12})
DELETE /api/v1/wishlist/{product_id}    remove it
"""

from fastapi import APIRouter, Depends, Path, Response
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.embedding import get_embedder, get_optional_qdrant
from app.models.user import User
from app.schemas.products import ReasonRead, ScoreBreakdownRead
from app.schemas.wishlist import (
    WishlistAdd,
    WishlistIds,
    WishlistItemRead,
    WishlistPage,
)
from app.services import wishlist as service
from app.services.embedder import Embedder

router = APIRouter(prefix="/api/v1/wishlist", tags=["wishlist"])


def _read(entry: service.RatedWishlistItem) -> WishlistItemRead:
    item, rated = entry.item, entry.rated
    product, offer = rated.product, rated.best_offer
    price = offer.price if offer else None
    change = (
        price - item.saved_price
        if price is not None and item.saved_price is not None
        else None
    )
    breakdown = rated.breakdown
    return WishlistItemRead(
        id=item.id,
        product_id=product.id,
        saved_at=item.created_at,
        name=product.name,
        brand=product.brand,
        category_id=product.category_id,
        image_url=product.image_url,
        saved_price=item.saved_price,
        price=price,
        currency=offer.currency if offer else item.saved_currency,
        price_change=change,
        price_changed=bool(change),
        available=offer is not None,
        shop_name=offer.shop.name if offer else None,
        product_url=offer.product_url if offer else None,
        verdict=rated.result.verdict,
        reason=rated.result.reason,
        score=rated.score,
        score_breakdown=(
            ScoreBreakdownRead(
                need_match=breakdown.need_match,
                payment_fit=breakdown.payment_fit,
                value_for_price=breakdown.value_for_price,
                budget_fit=breakdown.budget_fit,
            )
            if breakdown
            else None
        ),
        reasons=[ReasonRead(code=str(r.code), text=r.text) for r in rated.reasons],
    )


@router.get("", response_model=WishlistPage)
def list_wishlist(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    qdrant: QdrantClient | None = Depends(get_optional_qdrant),
    embedder: Embedder | None = Depends(get_embedder),
) -> WishlistPage:
    items, has_budget = service.list_items(db, user, qdrant=qdrant, embedder=embedder)
    return WishlistPage(
        items=[_read(entry) for entry in items], total=len(items), has_budget=has_budget
    )


@router.get("/ids", response_model=WishlistIds)
def list_wishlist_ids(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> WishlistIds:
    return WishlistIds(product_ids=service.saved_product_ids(db, user))


@router.post("", response_model=WishlistIds, status_code=201)
def add_to_wishlist(
    body: WishlistAdd,
    response: Response,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> WishlistIds:
    """201 when saved, 200 when it was already saved. Returns every saved id."""
    _, created = service.add_item(db, user, body.product_id)
    if not created:
        response.status_code = 200
    return WishlistIds(product_ids=service.saved_product_ids(db, user))


@router.delete("/{product_id}", status_code=204)
def remove_from_wishlist(
    product_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    service.remove_item(db, user, product_id)
    return Response(status_code=204)
