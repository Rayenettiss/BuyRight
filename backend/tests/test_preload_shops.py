"""preload_shops saves what an adapter returns, and one failing shop doesn't stop the rest."""

from decimal import Decimal

from sqlalchemy import select

from app.models.catalog import ProductOffer, Shop
from scripts import preload_shops
from scripts.adapters.base import CatalogOffer, CatalogProduct
from scripts.seed_catalog import seed


class Fake:
    def __init__(self, slug):
        self.slug = slug

    def __enter__(self):
        if self.slug == "spacenet":
            raise RuntimeError("HTTP 403")
        return self

    def __exit__(self, *_):
        return False

    def products(self):
        return [CatalogProduct(f"pre-{self.slug}", "Real laptop", "Acme", None, "Laptops", {})]

    def offers(self):
        return [CatalogOffer(f"pre-{self.slug}", self.slug, "pre-1", Decimal("1234"), "https://x.test/1")]


def test_preload_saves_offers_and_reports_failures(db, monkeypatch, capsys):
    seed(db)
    monkeypatch.setattr(preload_shops, "SessionLocal", lambda: _Same(db))
    real = preload_shops.preload
    monkeypatch.setattr(preload_shops, "preload", lambda slug, pages: real(slug, pages, adapter_factory=Fake))

    assert preload_shops.main(["--max-pages", "1"]) == 1  # spacenet failed

    out = capsys.readouterr().out
    assert "tunisianet: 1 offers saved" in out and "spacenet: failed (HTTP 403)" in out
    shop = db.scalar(select(Shop).where(Shop.slug == "tunisianet"))
    assert db.scalar(select(ProductOffer).where(ProductOffer.shop_id == shop.id, ProductOffer.external_id == "pre-1"))


class _Same:
    """Hands the test session to `with SessionLocal() as db` without closing it."""

    def __init__(self, db):
        self.db = db

    def __enter__(self):
        return self.db

    def __exit__(self, *_):
        return False
