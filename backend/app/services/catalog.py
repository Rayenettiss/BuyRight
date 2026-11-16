from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models.catalog import Product, ProductOffer, Shop


def list_products(
    db: Session,
    *,
    page: int = 1,
    page_size: int = 20,
    category_id: int | None = None,
    search: str | None = None,
) -> tuple[list[Product], int]:
    stmt = select(Product).options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    count_stmt = select(Product.id)
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
        count_stmt = count_stmt.where(Product.category_id == category_id)
    if search:
        term = f"%{search.strip()}%"
        condition = or_(Product.name.ilike(term), Product.brand.ilike(term))
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = db.scalar(select(func.count()).select_from(count_stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Product.id).offset((page - 1) * page_size).limit(page_size)).unique().all()
    return rows, total


def get_product(db: Session, product_id: int) -> Product | None:
    return db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .options(selectinload(Product.offers).selectinload(ProductOffer.shop))
    )


def list_shops(db: Session) -> list[Shop]:
    return list(db.scalars(select(Shop).order_by(Shop.name)).all())
