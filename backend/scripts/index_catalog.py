"""Embed the catalog into Qdrant (``python -m scripts.index_catalog``).

    python -m scripts.index_catalog                    # index what changed
    python -m scripts.index_catalog --dry-run          # show the counts, write nothing
    python -m scripts.index_catalog --recreate         # drop and rebuild both collections
    python -m scripts.index_catalog --query "pc portable" --limit 5   # debug search

Needs the local model: ``pip install -r requirements-ml.txt``.
"""

import argparse
import sys

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.qdrant import get_qdrant
from app.services.embedder import FastEmbedEmbedder
from app.services.indexer import IndexerError, index_catalog, search_products


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.index_catalog",
        description="Chunk, embed and store the catalog in Qdrant.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="count what would change, write nothing"
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="drop and rebuild both Qdrant collections, re-embed everything",
    )
    parser.add_argument(
        "--query", metavar="TEXT", help="debug: search the indexed chunks and print the best products"
    )
    parser.add_argument("--limit", type=int, default=5, help="results for --query (default 5)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        embedder = FastEmbedEmbedder(settings.embedding_model)
    except Exception as exc:  # missing fastembed, model not downloadable...
        print(f"Error: cannot load the embedding model: {exc}", file=sys.stderr)
        return 1
    qdrant = get_qdrant()

    with SessionLocal() as session:
        if args.query:
            hits = search_products(session, qdrant, embedder, args.query, limit=args.limit)
            if not hits:
                print("No result (is the catalog indexed?)")
            for hit in hits:
                price = f"{hit.payload['price']:.3f}" if hit.payload["price"] is not None else "no price"
                print(
                    f"{hit.score:.3f}  {hit.product.name}  "
                    f"({hit.payload['category']}, {price}, {hit.payload['availability']})"
                )
            return 0

        try:
            result = index_catalog(
                session, qdrant, embedder, dry_run=args.dry_run, recreate=args.recreate
            )
        except IndexerError as exc:
            session.rollback()
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if not args.dry_run:  # a dry run wrote nothing
            session.commit()

    title = "Dry run (nothing written)" if result.dry_run else "Indexing done"
    print(f"{title} with model {embedder.model_name}")
    print(f"  products seen     : {result.products_seen}")
    print(f"  chunks embedded   : {result.chunks_embedded}")
    print(f"  chunks unchanged  : {result.chunks_unchanged}")
    print(f"  chunks deleted    : {result.chunks_deleted}")
    print(f"  products deleted  : {result.products_deleted}")
    print(f"  payloads updated  : {result.payloads_updated}")
    print(f"  embedding calls   : {result.embedding_calls}")
    if result.failures:
        print(f"  FAILURES          : {result.failures} (Qdrant errors, rerun to retry)")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
