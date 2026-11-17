from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.errors import AppError
from app.models.profile import Category
from app.schemas.catalog import CategoryRead, ProductPage, ProductRead, ShopRead
from app.services import catalog

router = APIRouter(prefix="/api/v1/catalog", tags=["catalog"])


@router.get("/products", response_model=ProductPage)
def products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    category_id: int | None = Query(None, gt=0),
    search: str | None = Query(None, min_length=1),
    db: Session = Depends(get_db),
):
    items, total = catalog.list_products(db, page=page, page_size=page_size, category_id=category_id, search=search)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


@router.get("/products/{product_id}", response_model=ProductRead)
def product(product_id: int = Path(gt=0), db: Session = Depends(get_db)):
    item = catalog.get_product(db, product_id)
    if item is None:
        raise AppError(404, "PRODUCT_NOT_FOUND", "Product not found")
    return item


@router.get("/shops", response_model=list[ShopRead])
def shops(db: Session = Depends(get_db)):
    return catalog.list_shops(db)


@router.get("/categories", response_model=list[CategoryRead])
def categories(db: Session = Depends(get_db)):
    return list(db.scalars(select(Category).order_by(Category.name)))
