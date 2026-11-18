"""Preload real products from the shop sites into the catalog, before a demo.

Run from backend (needs internet; run python -m scripts.seed_catalog first):
    python -m scripts.preload_shops --max-pages 3
    python -m scripts.preload_shops --shop spacenet --max-pages 5

Uses the same adapters and save code as the scan. After it, a scan works even
without internet (SCAN_MODE=catalog), with real names, prices and photos.
"""

import argparse

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models.catalog import Shop
from app.services.scan_runner import ADAPTERS, save_collected


def preload(slug: str, max_pages: int, adapter_factory=None) -> int:
    """Read one shop and save its products; returns the offers saved."""
    with SessionLocal() as db:
        shop = db.scalar(select(Shop).where(Shop.slug == slug))
        if shop is None:
            raise SystemExit(f"Shop {slug} is not in the database. Run python -m scripts.seed_catalog first.")
        if adapter_factory is None:
            import importlib

            module_name, class_name = ADAPTERS[slug]
            adapter_class = getattr(importlib.import_module(module_name), class_name)
            adapter = adapter_class(max_pages=max_pages)
        else:
            adapter = adapter_factory(slug)
        with adapter as live:
            products, offers = live.products(), live.offers()
        saved = save_collected(db, shop, products, offers)
        db.commit()
        return saved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shop", choices=["all", *ADAPTERS], default="all")
    parser.add_argument("--max-pages", type=int, default=3)
    args = parser.parse_args(argv)

    failures = 0
    for slug in ADAPTERS if args.shop == "all" else [args.shop]:
        try:
            print(f"{slug}: {preload(slug, args.max_pages)} offers saved")
        except Exception as exc:  # one blocked shop must not stop the others
            failures += 1
            print(f"{slug}: failed ({' '.join(str(exc).split())[:160]})")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
