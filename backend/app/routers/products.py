"""GET /products and GET /products/{id} (M5-04): the catalog with the
logged-in user's verdict, filterable by category, shop and verdict, sortable
by verdict (rule 14), price or score. Each product also carries its
recommendation score, breakdown and reasons (rule 15)."""

from datetime import date

from fastapi import APIRouter, Depends, Path, Query
from qdrant_client import QdrantClient
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.core.embedding import get_embedder, get_optional_qdrant
from app.core.errors import AppError
from app.models.user import User
from app.routers.offers import get_offer_checker
from app.schemas.catalog import OfferRead, ShopRead
from app.schemas.products import (
    AdviceFactRead,
    AffordabilityRead,
    AlternativeRead,
    BlockerRead,
    InstalmentOptionRead,
    InstalmentSimulationRead,
    ProductAdvice,
    ProductDetail,
    ProductListItem,
    ProductListPage,
    ProductSort,
    ReasonRead,
    ScoreBreakdownRead,
    SpecDifferenceRead,
)
from app.services import advice as advice_service
from app.services import affordability, offer_check
from app.services import products as service
from app.services.embedder import Embedder
from app.services.explainer import GeminiExplainer, explain, get_explainer
from app.verdict.engine import blocker_text
from app.verdict.types import Verdict

router = APIRouter(prefix="/api/v1/products", tags=["products"])


def _breakdown(item: service.RatedProduct) -> ScoreBreakdownRead | None:
    b = item.breakdown
    if b is None:
        return None
    return ScoreBreakdownRead(
        need_match=b.need_match,
        payment_fit=b.payment_fit,
        value_for_price=b.value_for_price,
        budget_fit=b.budget_fit,
    )


def _reasons(item: service.RatedProduct) -> list[ReasonRead]:
    return [ReasonRead(code=str(r.code), text=r.text) for r in item.reasons]


def _blocker(item: service.RatedProduct) -> BlockerRead | None:
    result = item.result
    if result.blocker is None:
        return None
    return BlockerRead(
        code=str(result.blocker),
        text=blocker_text(result.blocker, result.blocker_amount),
        amount=result.blocker_amount,
    )


def _list_item(item: service.RatedProduct) -> ProductListItem:
    offer = item.best_offer
    assert offer is not None  # the list only keeps products with a usable offer
    product = item.product
    return ProductListItem(
        id=product.id,
        name=product.name,
        brand=product.brand,
        category_id=product.category_id,
        image_url=product.image_url,
        price=offer.price,
        currency=offer.currency,
        offer_id=offer.id,
        product_url=offer.product_url,
        availability=offer.availability,
        shop=ShopRead.model_validate(offer.shop),
        offers_count=len(product.offers),
        verdict=item.result.verdict,
        reason=item.result.reason,
        blocker=_blocker(item),
        score=item.score,
        score_breakdown=_breakdown(item),
        reasons=_reasons(item),
        last_seen_at=service.last_seen_at(product),
        price_stale=offer_check.is_stale(offer),
    )


@router.get("", response_model=ProductListPage)
def list_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category_id: int | None = Query(None, gt=0),
    shop_id: int | None = Query(None, gt=0),
    verdict: list[Verdict] | None = Query(
        None, description="Repeat to allow several: ?verdict=in_budget&verdict=stretch"
    ),
    has_verdict: bool | None = Query(
        None,
        description="Set false to return only products without a verdict (no-verdict).",
    ),
    search: str | None = Query(None, min_length=1),
    sort: ProductSort = Query(ProductSort.VERDICT),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    qdrant: QdrantClient | None = Depends(get_optional_qdrant),
    embedder: Embedder | None = Depends(get_embedder),
) -> ProductListPage:
    items, total, has_budget = service.list_products(
        db,
        user,
        page=page,
        page_size=page_size,
        category_id=category_id,
        shop_id=shop_id,
        verdicts=verdict,
        has_verdict=has_verdict,
        search=search,
        sort=sort,
        qdrant=qdrant,
        embedder=embedder,
    )
    return ProductListPage(
        items=[_list_item(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        has_budget=has_budget,
    )


@router.get("/{product_id}", response_model=ProductDetail)
def get_product(
    product_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    qdrant: QdrantClient | None = Depends(get_optional_qdrant),
    embedder: Embedder | None = Depends(get_embedder),
    checker: offer_check.CheckerFactory = Depends(get_offer_checker),
) -> ProductDetail:
    found = service.get_product(
        db, user, product_id, qdrant=qdrant, embedder=embedder, checker=checker
    )
    if found is None:
        raise AppError(404, "PRODUCT_NOT_FOUND", "Product not found")
    item, has_budget = found
    product, result = item.product, item.result
    instalment = result.feasible_instalment
    affordable, simulation = (
        affordability.for_user(user, item, date.today()) if has_budget else (None, [])
    )
    return ProductDetail(
        id=product.id,
        catalog_key=product.catalog_key,
        name=product.name,
        brand=product.brand,
        description=product.description,
        category_id=product.category_id,
        specifications=product.specifications,
        image_url=product.image_url,
        offers=[OfferRead.model_validate(offer) for offer in product.offers],
        best_offer=OfferRead.model_validate(item.best_offer) if item.best_offer else None,
        verdict=result.verdict,
        reason=result.reason,
        cash_allowed=result.cash_allowed,
        months_to_save=result.months_to_save,
        feasible_instalment=(
            InstalmentOptionRead(
                monthly_amount=instalment.monthly_amount,
                num_months=instalment.num_months,
                total=instalment.total,
            )
            if instalment
            else None
        ),
        score=item.score,
        score_breakdown=_breakdown(item),
        reasons=_reasons(item),
        last_seen_at=service.last_seen_at(product),
        price_stale=item.best_offer is not None and offer_check.is_stale(item.best_offer),
        has_budget=has_budget,
        affordable_from=(
            AffordabilityRead(
                code=str(affordable.code),
                date=affordable.on,
                months=affordable.months,
                text=affordable.text,
            )
            if affordable
            else None
        ),
        instalment_simulation=[
            InstalmentSimulationRead(**vars(s)) for s in simulation
        ],
    )

@router.get("/{product_id}/advice", response_model=ProductAdvice)
def get_product_advice(
    product_id: int = Path(gt=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    qdrant: QdrantClient | None = Depends(get_optional_qdrant),
    embedder: Embedder | None = Depends(get_embedder),
    explainer: GeminiExplainer | None = Depends(get_explainer),
) -> ProductAdvice:
    """What the user can do about this product (wait for payday, instalments,
    saving) and better options nearby, computed by rules; the paragraph is
    worded by AI from those facts, or by a fixed template."""
    found = service.get_product(db, user, product_id, qdrant=qdrant, embedder=embedder)
    if found is None:
        raise AppError(404, "PRODUCT_NOT_FOUND", "Product not found")
    item, _ = found
    facts = advice_service.build_advice(db, user, item, qdrant=qdrant, embedder=embedder)
    explanation = explain(facts, explainer)
    return ProductAdvice(
        product_id=product_id,
        has_budget=facts.has_budget,
        explanation=explanation.text,
        explanation_source=str(explanation.source),
        facts=[
            AdviceFactRead(
                code=str(f.code),
                text=f.text,
                amount=f.amount,
                date=f.on,
                months=f.months,
                fits=f.fits,
            )
            for f in facts.facts
        ],
        alternatives=[
            AlternativeRead(
                kind=str(a.kind),
                product=_list_item(a.item),
                price_difference=a.price_difference,
                similarity=a.similarity,
                spec_differences=[
                    SpecDifferenceRead(name=d.name, this=d.this, other=d.other)
                    for d in a.spec_diffs
                ],
            )
            for a in facts.alternatives
        ],
    )
