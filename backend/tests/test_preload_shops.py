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
    monkeypatch.setattr(preload_shops, "preload", lambda slug, *args, **_: real(slug, *args, adapter_factory=Fake))

    assert preload_shops.main(["--max-pages", "1", "--sequential"]) == 1  # spacenet failed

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


def test_shops_run_at_the_same_time_with_the_time_limit(monkeypatch, capsys):
    import threading

    calls = []
    both_started = threading.Barrier(3, timeout=5)  # fails if the shops run one by one

    def fake_preload(slug, max_products, time_budget=None, **_):
        calls.append((slug, max_products, time_budget))
        both_started.wait()
        if slug == "spacenet":
            raise RuntimeError("HTTP 403")
        return 7

    monkeypatch.setattr(preload_shops, "preload", fake_preload)

    assert preload_shops.main(["--minutes", "2"]) == 1

    out = capsys.readouterr().out
    assert "tunisianet: 7 offers saved" in out and "spacenet: failed (HTTP 403)" in out
    assert sorted(calls) == sorted((slug, 1000, 120.0) for slug in preload_shops.ADAPTERS)


def test_minutes_zero_means_no_time_limit(monkeypatch):
    calls = []
    monkeypatch.setattr(
        preload_shops, "preload", lambda slug, n, budget=None, **_: calls.append(budget) or 1
    )

    assert preload_shops.main(["--shop", "tunisianet", "--minutes", "0"]) == 0
    assert calls == [None]


def test_each_product_is_printed_as_it_is_read(capsys):
    from scripts.adapters.base import CatalogOffer, CatalogProduct

    show = preload_shops.printer("tunisianet", verbose=True)
    show("plan", 2)
    show("product", (CatalogProduct("k", "HP 250 G9", "HP", None, "Laptops", {}),
                     CatalogOffer("k", "tunisianet", "e", Decimal("1499"), "https://x.test/1")))
    show("skipped", ("https://x.test/2", "not a product page"))
    show("stopped", "time is up")

    out = capsys.readouterr().out.splitlines()
    assert out[0] == "[tunisianet] 2 product pages to read"
    assert out[1] == "[tunisianet]    1  HP 250 G9  |  1,499 TND  |  Laptops"
    assert "skip  https://x.test/2  (not a product page)" in out[2]
    assert out[3] == "[tunisianet] stopped: time is up"
