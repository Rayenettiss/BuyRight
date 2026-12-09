from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, TimestampMixin
from app.models.enums import ShopReader, text_enum

if TYPE_CHECKING:
    from app.models.profile import Category


class Product(TimestampMixin, Base):
    __tablename__ = "products"
    __table_args__ = (CheckConstraint("length(trim(name)) > 0", name="name_nonempty"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    catalog_key: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    brand: Mapped[str | None] = mapped_column(String(100), index=True)
    description: Mapped[str | None] = mapped_column(Text)
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    specifications: Mapped[dict | None] = mapped_column(JSON)
    image_url: Mapped[str | None] = mapped_column(String(1000))

    category: Mapped[Category] = relationship()
    offers: Mapped[list[ProductOffer]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )


class Shop(TimestampMixin, Base):
    __tablename__ = "shops"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    base_url: Mapped[str] = mapped_column(String(500))
    domain: Mapped[str] = mapped_column(String(255), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    # BUILTIN: the adapter registered for the slug (if any). WEB_CATALOG: the generic
    # reader built from base_url, always behind the SSRF guard (shops added by link).
    reader: Mapped[ShopReader] = mapped_column(
        text_enum(ShopReader, "shop_reader"),
        default=ShopReader.BUILTIN,
        server_default=ShopReader.BUILTIN.name,
    )
    # Who added the shop by link. The shop stays when the user is deleted.
    added_by_user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    offers: Mapped[list[ProductOffer]] = relationship(
        back_populates="shop", cascade="all, delete-orphan", passive_deletes=True
    )


class ProductOffer(TimestampMixin, Base):
    __tablename__ = "product_offers"
    __table_args__ = (
        UniqueConstraint(
            "shop_id", "external_id", name="uq_product_offers_shop_external_id"
        ),
        CheckConstraint("price >= 0", name="price_nonnegative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    shop_id: Mapped[int] = mapped_column(
        ForeignKey("shops.id", ondelete="CASCADE"), index=True
    )
    external_id: Mapped[str] = mapped_column(String(160))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    currency: Mapped[str] = mapped_column(String(3), default="TND", server_default="TND")
    product_url: Mapped[str] = mapped_column(String(1000))
    availability: Mapped[str] = mapped_column(String(40), default="unknown", server_default="unknown")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    product: Mapped[Product] = relationship(back_populates="offers")
    shop: Mapped[Shop] = relationship(back_populates="offers")


class ProductChunk(Base):
    """One embeddable piece of text of a product (see app/services/chunking.py).

    ``content_hash`` lets the indexer skip chunks whose text did not change.
    ``embedded_at`` stays NULL until the vector is safely stored in Qdrant.
    """

    __tablename__ = "product_chunks"
    __table_args__ = (
        UniqueConstraint("product_id", "chunk_idx", name="uq_product_chunks_product_idx"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"), index=True
    )
    chunk_idx: Mapped[int] = mapped_column(Integer)
    chunk_type: Mapped[str] = mapped_column(String(20))  # a ChunkType value
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))  # sha256 hex of text
    embedding_model: Mapped[str | None] = mapped_column(String(200))
    embedded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    product: Mapped[Product] = relationship()
