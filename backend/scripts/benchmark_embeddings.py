"""Compare local embedding models on a committed test set (doc 06 sections 3 and 9).

    python -m scripts.benchmark_embeddings
    python -m scripts.benchmark_embeddings --models intfloat/multilingual-e5-small,intfloat/multilingual-e5-large
    python -m scripts.benchmark_embeddings --embedder fake --output tmp-report.md   # dry run

Everything runs in memory: no Postgres, no Qdrant, nothing is written but the
report. The test data (scripts/benchmark_data) has no prices and never goes to the
database. The real models need ``pip install -r requirements-ml.txt`` and are
downloaded on the first run.

Three variants are compared for each model:

* ``names``: one text per product, ``"{brand} {name}"``;
* ``identity``: the identity chunk only;
* ``all_chunks``: identity + specs + description chunks. A product scores its best
  chunk plus ``SECOND_CHUNK_WEIGHT`` x its second best chunk (doc 06 section 5.4).

The command exits 0 if at least one model ran, 1 otherwise.
"""

import argparse
import json
import math
import platform
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import median

from app.services.chunking import build_chunks
from app.services.embedder import Embedder, FakeEmbedder, FastEmbedEmbedder
from app.services.search_metrics import (
    Aggregate,
    QueryScore,
    aggregate,
    aggregate_by,
    percentile,
    recall_at_k,
    reciprocal_rank,
)

DEFAULT_MODELS = "sentence-transformers/paraphrase-multilingual-mpnet-base-v2,intfloat/multilingual-e5-small"
FALLBACK_MODELS = "intfloat/multilingual-e5-small,intfloat/multilingual-e5-large"
VARIANTS = ("names", "identity", "all_chunks")
TOP_K = 10
SECOND_CHUNK_WEIGHT = 0.1
LANG_ORDER = ("fr", "en", "ar")
KIND_ORDER = ("specs", "vague", "exact")

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR / "benchmark_data"
DEFAULT_OUTPUT = SCRIPT_DIR.parent.parent / "docs" / "embedding-benchmark.md"

EmbedderFactory = Callable[[str], Embedder]


@dataclass(frozen=True)
class BenchProduct:
    """Same attributes as the fields ``build_chunks`` reads from a product."""

    key: str
    name: str
    brand: str | None
    category: str | None
    description: str | None
    specifications: dict | None


@dataclass(frozen=True)
class BenchQuery:
    id: str
    text: str
    lang: str
    kind: str
    relevant: tuple[str, ...]


@dataclass(frozen=True)
class VariantResult:
    variant: str
    texts: int
    recall: float
    mrr: float
    by_lang: dict[str, Aggregate]
    by_kind: dict[str, Aggregate]
    index_seconds: float
    latency_median_ms: float
    latency_p95_ms: float


@dataclass(frozen=True)
class ModelResult:
    model: str
    dim: int
    variants: list[VariantResult] = field(default_factory=list)


@dataclass(frozen=True)
class ModelFailure:
    model: str
    error: str


# --- data -----------------------------------------------------------------


def load_products(path: Path | None = None) -> list[BenchProduct]:
    raw = json.loads((path or DATA_DIR / "products.json").read_text(encoding="utf-8"))
    return [
        BenchProduct(
            key=item["key"],
            name=item["name"],
            brand=item.get("brand"),
            category=item.get("category"),
            description=item.get("description"),
            specifications=item.get("specifications"),
        )
        for item in raw
    ]


def load_queries(path: Path | None = None) -> list[BenchQuery]:
    raw = json.loads((path or DATA_DIR / "queries.json").read_text(encoding="utf-8"))
    return [
        BenchQuery(
            id=item["id"],
            text=item["text"],
            lang=item["lang"],
            kind=item["kind"],
            relevant=tuple(item["relevant"]),
        )
        for item in raw
    ]


# --- variants -------------------------------------------------------------


def product_chunks(product: BenchProduct):
    """The real chunk builder, fed with the fixture's fields."""
    return build_chunks(
        name=product.name,
        brand=product.brand,
        category=product.category,
        description=product.description,
        specifications=product.specifications,
    )


def variant_texts(
    products: Sequence[BenchProduct], variant: str
) -> list[tuple[str, str]]:
    """``(product_key, text)`` pairs to embed for a variant."""
    pairs: list[tuple[str, str]] = []
    for product in products:
        if variant == "names":
            pairs.append((product.key, f"{product.brand or ''} {product.name}".strip()))
            continue
        chunks = product_chunks(product)
        if variant == "identity":
            chunks = chunks[:1]  # the identity chunk is always chunk_idx 0
        elif variant != "all_chunks":
            raise ValueError(f"unknown variant: {variant}")
        pairs.extend((product.key, chunk.text) for chunk in chunks)
    return pairs


# --- ranking --------------------------------------------------------------


def _normalised(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(math.sumprod(vector, vector)) or 1.0
    return [x / norm for x in vector]


def product_scores(
    chunk_scores: Sequence[tuple[str, float]],
) -> dict[str, float]:
    """Best chunk score + ``SECOND_CHUNK_WEIGHT`` x second best, per product."""
    per_product: dict[str, list[float]] = {}
    for key, score in chunk_scores:
        per_product.setdefault(key, []).append(score)
    result = {}
    for key, scores in per_product.items():
        scores.sort(reverse=True)
        second = scores[1] if len(scores) > 1 else 0.0
        result[key] = scores[0] + SECOND_CHUNK_WEIGHT * second
    return result


def rank_products(
    query_vector: Sequence[float],
    keys: Sequence[str],
    vectors: Sequence[Sequence[float]],
) -> list[str]:
    """Product keys, best first (cosine; ties broken by key so runs are stable)."""
    query = _normalised(query_vector)
    scored = product_scores(
        [(key, math.sumprod(query, vec)) for key, vec in zip(keys, vectors, strict=True)]
    )
    return sorted(scored, key=lambda key: (-scored[key], key))


# --- one model ------------------------------------------------------------


def run_variant(
    embedder: Embedder,
    products: Sequence[BenchProduct],
    queries: Sequence[BenchQuery],
    variant: str,
) -> VariantResult:
    pairs = variant_texts(products, variant)
    keys = [key for key, _ in pairs]

    started = time.perf_counter()
    vectors = [
        _normalised(v) for v in embedder.embed_passages([text for _, text in pairs])
    ]
    index_seconds = time.perf_counter() - started

    scores: list[QueryScore] = []
    latencies: list[float] = []
    for query in queries:
        started = time.perf_counter()
        ranked = rank_products(embedder.embed_query(query.text), keys, vectors)
        latencies.append((time.perf_counter() - started) * 1000)
        scores.append(
            QueryScore(
                recall=recall_at_k(ranked, query.relevant, TOP_K),
                rr=reciprocal_rank(ranked, query.relevant),
                lang=query.lang,
                kind=query.kind,
            )
        )
    overall = aggregate(scores)
    return VariantResult(
        variant=variant,
        texts=len(pairs),
        recall=overall.recall,
        mrr=overall.mrr,
        by_lang=aggregate_by(scores, "lang"),
        by_kind=aggregate_by(scores, "kind"),
        index_seconds=index_seconds,
        latency_median_ms=median(latencies) if latencies else 0.0,
        latency_p95_ms=percentile(latencies, 95),
    )


def run_model(
    embedder: Embedder,
    products: Sequence[BenchProduct],
    queries: Sequence[BenchQuery],
) -> ModelResult:
    if queries:
        embedder.embed_query(queries[0].text)  # warm-up: first call is not representative
    result = ModelResult(model=embedder.model_name, dim=embedder.dim)
    for variant in VARIANTS:
        result.variants.append(run_variant(embedder, products, queries, variant))
    return result


# --- report ---------------------------------------------------------------


def _ordered(values: set[str], preferred: Sequence[str]) -> list[str]:
    return [v for v in preferred if v in values] + sorted(values - set(preferred))


def _row(cells: Sequence[object]) -> str:
    return "| " + " | ".join(str(c) for c in cells) + " |"


def render_report(
    results: Sequence[ModelResult],
    failures: Sequence[ModelFailure],
    products: Sequence[BenchProduct],
    queries: Sequence[BenchQuery],
    *,
    embedder_kind: str,
    today: str | None = None,
) -> str:
    chunk_counts = {v: len(variant_texts(products, v)) for v in VARIANTS}
    langs = _ordered({q.lang for q in queries}, LANG_ORDER)
    kinds = _ordered({q.kind for q in queries}, KIND_ORDER)
    lines = [
        "# Embedding benchmark",
        "",
        f"- Date: {today or datetime.now(UTC).date().isoformat()}",
        f"- Machine: {platform.platform()}, Python {platform.python_version()}, "
        f"{platform.machine() or 'unknown CPU'}",
        f"- Embedder: {embedder_kind}",
        f"- Dataset: {len(products)} products, {len(queries)} queries, "
        f"texts embedded per variant: "
        + ", ".join(f"{v} {n}" for v, n in chunk_counts.items()),
        f"- Metrics: recall@{TOP_K} and MRR; latency = query embedding + ranking "
        "(ranking is plain Python here, so it is slower than Qdrant).",
        "",
    ]
    if embedder_kind == "fake":
        lines += [
            "> **Dry run with the fake embedder: the numbers mean nothing.** "
            "Run without `--embedder fake` to compare real models.",
            "",
        ]
    if results:
        lines += [
            "## Results",
            "",
            _row(
                ["Model", "Dim", "Variant", "Texts", f"Recall@{TOP_K}", "MRR",
                 "Index time (s)", "Query median (ms)", "Query p95 (ms)"]
            ),
            _row(["---"] * 9),
        ]
        for res in results:
            for v in res.variants:
                lines.append(
                    _row(
                        [res.model, res.dim, v.variant, v.texts, f"{v.recall:.3f}",
                         f"{v.mrr:.3f}", f"{v.index_seconds:.1f}",
                         f"{v.latency_median_ms:.1f}", f"{v.latency_p95_ms:.1f}"]
                    )
                )
        lines += [
            "",
            f"## Recall@{TOP_K} by language and by kind of query",
            "",
            _row(["Model", "Variant", *langs, *kinds]),
            _row(["---"] * (2 + len(langs) + len(kinds))),
        ]
        for res in results:
            for v in res.variants:
                cells = [res.model, v.variant]
                cells += [f"{v.by_lang[g].recall:.3f}" if g in v.by_lang else "-" for g in langs]
                cells += [f"{v.by_kind[g].recall:.3f}" if g in v.by_kind else "-" for g in kinds]
                lines.append(_row(cells))
        counts_lang = ", ".join(f"{g} {sum(q.lang == g for q in queries)}" for g in langs)
        counts_kind = ", ".join(f"{g} {sum(q.kind == g for q in queries)}" for g in kinds)
        lines += ["", f"Queries per language: {counts_lang}. Per kind: {counts_kind}.", ""]

    else:
        lines += ["## Results", "", "No model ran.", ""]

    lines += ["## Failed models", ""]
    if failures:
        lines += [f"- **FAILED** `{f.model}`: {f.error}" for f in failures]
        if any("bge-m3" in f.model.casefold() for f in failures):
            lines += [
                "",
                "`BAAI/bge-m3` may not be loadable as a dense model in fastembed. "
                f"Rerun with `--models {FALLBACK_MODELS}` to compare the e5 sizes instead.",
            ]
    else:
        lines.append("None.")
    lines += [
        "",
        "## Decision",
        "",
        "To fill in by the team: chosen model, chosen variant, why "
        "(quality, latency near 1 s for instant results, download size), date.",
        "",
    ]
    return "\n".join(lines)


# --- command line ---------------------------------------------------------


def _default_factory(embedder_kind: str) -> EmbedderFactory:
    if embedder_kind == "fake":
        return lambda name: FakeEmbedder(model_name=name)
    return FastEmbedEmbedder


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.benchmark_embeddings",
        description="Compare embedding models on the committed test set (in memory).",
    )
    parser.add_argument(
        "--models",
        default=DEFAULT_MODELS,
        help=f"comma-separated model names (default: {DEFAULT_MODELS})",
    )
    parser.add_argument(
        "--embedder",
        choices=("fastembed", "fake"),
        default="fastembed",
        help="fake = deterministic dry run, no download, meaningless numbers",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Markdown report to write (default: {DEFAULT_OUTPUT})",
    )
    return parser


def main(argv: list[str] | None = None, embedder_factory: EmbedderFactory | None = None) -> int:
    args = _parser().parse_args(argv)
    factory = embedder_factory or _default_factory(args.embedder)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models:
        print("Error: --models is empty", file=sys.stderr)
        return 1
    products = load_products()
    queries = load_queries()

    results: list[ModelResult] = []
    failures: list[ModelFailure] = []
    for model in models:
        print(f"Running {model} ...", file=sys.stderr)
        try:
            embedder = factory(model)
            results.append(run_model(embedder, products, queries))
        except Exception as exc:  # missing fastembed, download error, unsupported model
            failures.append(ModelFailure(model, f"{type(exc).__name__}: {exc}"))
            print(f"FAILED {model}: {exc}", file=sys.stderr)

    report = render_report(
        results, failures, products, queries, embedder_kind=args.embedder
    )
    print(report)
    if not results:
        print("Error: no model could run, report not written.", file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
    print(f"Report written to {args.output}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
