"""Search history endpoints (M6-05): list, open, delete one, clear all.

Searches are written by the search endpoint (M6-04) through
app.services.search_history.create_search / save_search_results.
"""

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.search_history import (
    SearchHistoryDetail,
    SearchHistoryItem,
    SearchHistoryPage,
    SearchResultItem,
)
from app.services import search_history as service

router = APIRouter(prefix="/api/v1/search-history", tags=["search-history"])


@router.get("", response_model=SearchHistoryPage)
def list_search_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SearchHistoryPage:
    items, total = service.list_searches(db, user, page=page, page_size=page_size)
    return SearchHistoryPage(
        items=[SearchHistoryItem.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{search_id}", response_model=SearchHistoryDetail)
def get_search_history(
    search_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> SearchHistoryDetail:
    search, rated, has_budget = service.get_search(db, user, search_id)
    results = []
    for result, item in rated:
        offer = item.best_offer
        results.append(
            SearchResultItem(
                rank=result.rank,
                product_id=item.product.id,
                name=item.product.name,
                brand=item.product.brand,
                image_url=item.product.image_url,
                price_at_search=result.price_at_search,
                price=offer.price if offer else None,
                currency=offer.currency if offer else None,
                shop_name=offer.shop.name if offer else None,
                product_url=offer.product_url if offer else None,
                available=offer is not None,
                verdict=item.result.verdict,
                reason=item.result.reason,
            )
        )
    base = SearchHistoryItem.model_validate(search)
    return SearchHistoryDetail(**base.model_dump(), results=results, has_budget=has_budget)


@router.delete("/{search_id}", status_code=204)
def delete_search_history(
    search_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    service.delete_search(db, user, search_id)
    return Response(status_code=204)


@router.delete("", status_code=204)
def clear_search_history(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    service.clear_history(db, user)
    return Response(status_code=204)
