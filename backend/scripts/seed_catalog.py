"""Idempotently seed the demonstration catalog (``python -m scripts.seed_catalog``)."""
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models.catalog import Product, ProductOffer, Shop
from app.models.profile import Category
from scripts.adapters.demo import DemoAdapter

SHOPS = [
    {"name": "Tunisianet", "slug": "tunisianet", "base_url": "https://www.tunisianet.com.tn", "domain": "www.tunisianet.com.tn"},
    {"name": "SpaceNet", "slug": "spacenet", "base_url": "https://spacenet.tn", "domain": "spacenet.tn"},
    {"name": "Electro Tounes", "slug": "electro-tounes", "base_url": "https://et.com.tn", "domain": "et.com.tn"},
]
# Keep historic shop rows and offers for traceability, but keep retired shops
# out of the active catalog after the seed is run.
RETIRED_SHOP_SLUGS = ("mytek", "wiki")
CATEGORIES = [
    "Laptops",
    "Desktop PCs",
    "Monitors",
    "Printers",
    "Smartphones",
    "Tablets",
    "Accessories",
    "TVs",
    "Audio",
    "Home Cinema",
    "Refrigerators",
    "Washing Machines",
    "Dishwashers",
    "Coffee Machines",
    "Vacuum Cleaners",
    "Kitchen Appliances",
    "Gaming Consoles",
    "Gaming Accessories",
    # Categories the shop adapters also produce (web_catalog.CATEGORY_PATTERNS).
    "Peripherals",
    "Processors",
    "Graphics Cards",
    "Power Protection",
    "Printer Consumables",
]
CATEGORY_ALIASES = {"smartphones": "phones"}


def seed(session=None, *, extra: bool = False):
    """extra=True adds the demo products (the command line does; tests don't)."""
    owns_session = session is None
    session = session or SessionLocal()
    adapter = DemoAdapter(extra=extra)
    products_data = adapter.products()
    offers_data = adapter.offers()
    try:
        categories = {c.name.casefold(): c for c in session.scalars(select(Category)).all()}
        for name in CATEGORIES:
            key = name.casefold()
            if key not in categories and CATEGORY_ALIASES.get(key) in categories:
                # "Phones" is an existing onboarding category; reuse it rather
                # than introducing a duplicate category for smartphones.
                categories[key] = categories[CATEGORY_ALIASES[key]]
            elif key not in categories:
                category = Category(name=name)
                session.add(category)
                session.flush()
                categories[key] = category
        shops = {}
        for data in SHOPS:
            shop = session.scalar(select(Shop).where(Shop.slug == data["slug"]))
            if shop is None:
                shop = Shop(**data)
                session.add(shop)
                session.flush()
            else:
                for key, value in data.items():
                    setattr(shop, key, value)
            shops[shop.slug] = shop
        for shop in session.scalars(
            select(Shop).where(Shop.slug.in_(RETIRED_SHOP_SLUGS))
        ):
            shop.is_active = False
        products = {}
        for item in products_data:
            product = session.scalar(select(Product).where(Product.catalog_key == item.source_key))
            if product is None:
                product = Product(catalog_key=item.source_key, name=item.name, brand=item.brand, description=item.description, category_id=categories[item.category.casefold()].id, specifications=item.specifications, image_url=item.image_url)
                session.add(product)
                session.flush()
            else:
                product.name = item.name
                product.brand = item.brand
                product.description = item.description
                product.category_id = categories[item.category.casefold()].id
                product.specifications = item.specifications
                product.image_url = item.image_url
            products[item.source_key] = product
        seen_offer_ids = set()
        checked_at = datetime.now(UTC)
        for item in offers_data:
            shop = shops[item.shop_slug]
            seen_offer_ids.add((shop.id, item.external_id))
            offer = session.scalar(select(ProductOffer).where(ProductOffer.shop_id == shop.id, ProductOffer.external_id == item.external_id))
            if offer is None:
                offer = ProductOffer(shop_id=shop.id, external_id=item.external_id)
                session.add(offer)
            offer.product = products[item.product_key]
            offer.price = item.price
            offer.currency = item.currency
            offer.product_url = item.product_url
            offer.availability = item.availability
            offer.last_checked_at = checked_at
        # SessionLocal deliberately disables autoflush. Persist this batch
        # before querying for stale demo offers, and make repeated calls in a
        # single transaction observe the records just added.
        session.flush()
        # Only deactivate records owned by this demo dataset. The reserved
        # ``demo:`` prefix keeps this reconciliation from changing live offers.
        for offer in session.scalars(
            select(ProductOffer)
            .join(Shop)
            .where(
                Shop.slug.in_([shop["slug"] for shop in SHOPS]),
                ProductOffer.external_id.like("demo:%"),
            )
        ):
            if (offer.shop_id, offer.external_id) not in seen_offer_ids:
                offer.availability = "unavailable"
                offer.last_checked_at = checked_at
        session.flush()
        if owns_session:
            session.commit()
    except Exception:
        if owns_session:
            session.rollback()
        raise
    finally:
        if owns_session:
            session.close()


if __name__ == "__main__":
    seed(extra=True)
    print("Catalog demonstration data seeded.")
