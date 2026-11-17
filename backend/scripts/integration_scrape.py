
"""Manual live smoke check for public shop pages.

Run from backend:
    python -m scripts.integration_scrape --max-pages 1

This script never writes to the database.
"""

import argparse
from decimal import Decimal

from scripts.adapters.electro_tounes import ElectroTounesAdapter
from scripts.adapters.spacenet import SpaceNetAdapter
from scripts.adapters.tunisianet import TunisianetAdapter

ADAPTERS = {
    "tunisianet": TunisianetAdapter,
    "spacenet": SpaceNetAdapter,
    "electro-tounes": ElectroTounesAdapter,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shop", choices=["all", *ADAPTERS], default="all")
    parser.add_argument("--max-pages", type=int, default=25)
    args = parser.parse_args()

    if args.max_pages < 1:
        parser.error("--max-pages must be at least 1")

    shops = ADAPTERS if args.shop == "all" else {
        args.shop: ADAPTERS[args.shop]
    }

    failed = []

    for slug, adapter_type in shops.items():
        adapter = adapter_type(max_pages=args.max_pages)

        try:
            products = adapter.products()
            offers = adapter.offers()

            offers_by_key = {}
            for offer in offers:
                offers_by_key.setdefault(offer.product_key, []).append(offer)

            print(f"\n{'=' * 55}")
            print(f"SHOP: {slug}")
            print(f"Products: {len(products)}")
            print(f"Priced offers: {len(offers)}")

            if not products:
                print("ERROR: No products collected.")
                failed.append(slug)
                continue

            if not offers:
                print("ERROR: No priced offers collected.")
                failed.append(slug)
                continue

            for product in products[:3]:
                print(f"\nProduct: {product.name}")
                print(f"Brand: {product.brand or 'Unknown'}")
                print(f"Category: {product.category}")
                print(f"Specifications: {product.specifications or 'None'}")
                print(f"Image: {product.image_url or 'None'}")

                product_offers = offers_by_key.get(product.source_key, [])

                if not product_offers:
                    print("Offer: No matching offer")
                    continue

                for offer in product_offers:
                    if not isinstance(offer.price, Decimal):
                        print("WARNING: Price is not Decimal")

                    print(f"Price: {offer.price} {offer.currency}")
                    print(f"Availability: {offer.availability}")
                    print(f"Product URL: {offer.product_url}")

        except Exception as exc:
            print(
                f"\nERROR {slug}: "
                f"{type(exc).__name__}: {exc}"
            )
            failed.append(slug)

        finally:
            adapter.close()

    print(f"\n{'=' * 55}")
    print(f"RESULT: {len(shops) - len(failed)}/{len(shops)} shops successful")

    if failed:
        print("Failed shops:", ", ".join(failed))
        return 1

    print("All shops passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
