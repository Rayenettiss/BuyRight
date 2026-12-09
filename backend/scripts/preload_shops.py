"""Preload real products from the shop sites into the catalog, before a demo.

Run from backend (needs internet; run python -m scripts.seed_catalog first):
    python -m scripts.preload_shops                    # all shops at once, 5 minutes
    python -m scripts.preload_shops --minutes 10
    python -m scripts.preload_shops --shop spacenet --minutes 0 --max-products 100

The shops are read at the same time, each at the pace its robots.txt asks for
(SpaceNet: 10 s between pages), so no site is hit faster. When the time is up,
what was read is saved. Pages read in the last few hours are skipped, so running
it again brings new products. Same adapters and save code as the scan.
"""

import argparse
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.models.catalog import ProductOffer, Shop
from app.services.scan_runner import ADAPTERS, save_collected

_print_lock = threading.Lock()


def _say(text: str) -> None:
    with _print_lock:  # shops run in parallel: one whole line at a time
        print(text, flush=True)


def printer(slug: str, *, verbose: bool = False):
    """on_progress callback that prints each product as it is read."""
    count = 0

    def on_progress(kind: str, detail) -> None:
        nonlocal count
        if kind == "plan":
            _say(f"[{slug}] {detail} product pages to read")
        elif kind == "product":
            product, offer = detail
            count += 1
            price = f"{offer.price:,.0f} {offer.currency}" if offer else "no price"
            _say(f"[{slug}] {count:>4}  {product.name[:70]}  |  {price}  |  {product.category}")
        elif kind == "skipped" and verbose:
            url, reason = detail
            _say(f"[{slug}]  skip  {url}  ({reason[:80]})")
        elif kind == "stopped":
            _say(f"[{slug}] stopped: {str(detail)[:120]}")

    return on_progress


def preload(
    slug: str,
    max_products: int,
    time_budget: float | None = None,
    adapter_factory=None,
    *,
    on_progress=None,
) -> int:
    """Read one shop and save its products; returns the offers saved."""
    with SessionLocal() as db:
        shop = db.scalar(select(Shop).where(Shop.slug == slug))
        if shop is None:
            raise SystemExit(f"Shop {slug} is not in the database. Run python -m scripts.seed_catalog first.")
        fresh_since = datetime.now(UTC) - timedelta(hours=settings.scan_fresh_hours)
        recent = frozenset(
            db.scalars(
                select(ProductOffer.product_url).where(
                    ProductOffer.shop_id == shop.id, ProductOffer.last_checked_at >= fresh_since
                )
            ).all()
        )
        if adapter_factory is None:
            import importlib

            module_name, class_name = ADAPTERS[slug]
            adapter_class = getattr(importlib.import_module(module_name), class_name)
            adapter = adapter_class(
                max_pages=max_products,
                time_budget=time_budget,
                skip_urls=recent,
                on_progress=on_progress,
            )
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
    parser.add_argument(
        "--minutes", type=float, default=5,
        help="time per shop; what was read is saved when it is up (default 5, 0 = no limit)",
    )
    parser.add_argument(
        "--max-products", "--max-pages", dest="max_products", type=int, default=1000,
        help="product pages read per shop at most (default 1000; --max-pages is the old name)",
    )
    parser.add_argument(
        "--sequential", action="store_true", help="read the shops one after the other"
    )
    parser.add_argument("--quiet", action="store_true", help="only print the totals")
    parser.add_argument("--verbose", action="store_true", help="also print skipped pages and why")
    args = parser.parse_args(argv)

    if args.max_products < 1:
        parser.error("--max-products must be at least 1")
    if args.minutes < 0:
        parser.error("--minutes must be 0 or greater")

    slugs = list(ADAPTERS) if args.shop == "all" else [args.shop]
    budget = args.minutes * 60 if args.minutes > 0 else None
    limit = f"{args.minutes:g} min" if budget else "no time limit"
    print(f"Reading {', '.join(slugs)} ({limit}, up to {args.max_products} products each)...")
    started = time.monotonic()

    def run(slug: str) -> tuple[str, str, bool]:
        try:
            progress = None if args.quiet else printer(slug, verbose=args.verbose)
            saved = preload(slug, args.max_products, budget, on_progress=progress)
            return slug, f"{saved} offers saved", True
        except Exception as exc:  # one blocked shop must not stop the others
            return slug, f"failed ({' '.join(str(exc).split())[:160]})", False

    if args.sequential or len(slugs) == 1:
        results = [run(slug) for slug in slugs]
        for slug, message, _ in results:
            print(f"{slug}: {message}")
    else:
        results = []
        with ThreadPoolExecutor(max_workers=len(slugs)) as pool:
            for future in as_completed([pool.submit(run, slug) for slug in slugs]):
                slug, message, ok = future.result()
                results.append((slug, message, ok))
                print(f"{slug}: {message}", flush=True)

    print(f"Done in {(time.monotonic() - started) / 60:.1f} min. Next: python -m scripts.index_catalog")
    return 0 if all(ok for *_, ok in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
