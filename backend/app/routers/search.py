"""POST /search and GET /search/{id} (M6-04): keyword search with a price
parser, each result with the user's verdict. Every POST is saved in the search
history (rule 32); GET /search/{id} runs a saved search again without adding one."""

from fastapi import APIRouter, Depends, Path, Query
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.embedding import get_embedder, get_optional_qdrant
from app.models.user import User
from app.routers.products import _list_item
from app.schemas.products import ProductSort
from app.schemas.search import ParsedQueryRead, SearchPage, SearchRequest
from app.services import search as service
from app.services.embedder import Embedder
from app.verdict.types import Verdict

router = APIRouter(prefix="/api/v1/search", tags=["search"])


def _page(
    search_id: int,
    query: str | None,
    outcome: service.SearchOutcome,
    page: int,
    page_size: int,
) -> SearchPage:
    parsed = outcome.parsed
    return SearchPage(
        search_id=search_id,
        query=query,
        parsed=ParsedQueryRead(
            text=parsed.text,
            price_min=parsed.price_min,
            price_max=parsed.price_max,
            understood=parsed.understood,
        ),
        items=[_list_item(item) for item in outcome.items],
        total=outcome.total,
        page=page,
        page_size=page_size,
        has_budget=outcome.has_budget,
    )


@router.post("", response_model=SearchPage)
def search(
    body: SearchRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    qdrant: QdrantClient | None = Depends(get_optional_qdrant),
    embedder: Embedder | None = Depends(get_embedder),
) -> SearchPage:
    q = " ".join(body.q.split()) if body.q else None
    search_id, outcome = service.search_and_record(
        db,
        user,
        q=q,
        category_id=body.category_id,
        min_price=body.min_price,
        max_price=body.max_price,
        verdicts=body.verdict,
        sort=body.sort,
        page=body.page,
        page_size=body.page_size,
        qdrant=qdrant,
        embedder=embedder,
    )
    return _page(search_id, q, outcome, body.page, body.page_size)


@router.get("/{search_id}", response_model=SearchPage)
def get_search(
    search_id: int = Path(gt=0),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    sort: ProductSort = Query(ProductSort.VERDICT),
    verdict: list[Verdict] | None = Query(
        None, description="Repeat to allow several: ?verdict=in_budget&verdict=stretch"
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    qdrant: QdrantClient | None = Depends(get_optional_qdrant),
    embedder: Embedder | None = Depends(get_embedder),
) -> SearchPage:
    saved, outcome = service.rerun_search(
        db,
        user,
        search_id,
        verdicts=verdict,
        sort=sort,
        page=page,
        page_size=page_size,
        qdrant=qdrant,
        embedder=embedder,
    )
    return _page(saved.id, saved.query, outcome, page, page_size)
