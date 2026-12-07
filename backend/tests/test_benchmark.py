import json

import pytest

from app.models.enums import ChunkType
from app.services.embedder import FakeEmbedder
from app.services.search_metrics import (
    QueryScore,
    aggregate,
    aggregate_by,
    percentile,
    recall_at_k,
    reciprocal_rank,
)
from scripts import benchmark_embeddings as bench

# --- metrics ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("ranked", "relevant", "k", "expected"),
    [
        pytest.param(["a", "b", "c"], {"a"}, 10, 1.0, id="hit-at-1"),
        pytest.param(["x", "y", "a"], {"a"}, 10, 1.0, id="hit-at-3"),
        pytest.param(["x", "y", "z"], {"a"}, 10, 0.0, id="no-hit"),
        pytest.param(["a", "x", "b", "y"], {"a", "b", "c", "d"}, 10, 0.5, id="several"),
        pytest.param(["x", "y", "a"], {"a"}, 2, 0.0, id="k-cut-off-excludes"),
        pytest.param(["x", "y", "a"], {"a"}, 3, 1.0, id="k-cut-off-includes"),
        pytest.param(["a", "a", "b"], {"a", "b"}, 10, 1.0, id="duplicates-ignored"),
        pytest.param([], {"a"}, 10, 0.0, id="empty-ranking"),
    ],
)
def test_recall_at_k(ranked, relevant, k, expected):
    assert recall_at_k(ranked, relevant, k) == pytest.approx(expected)


@pytest.mark.parametrize(
    ("ranked", "relevant", "expected"),
    [
        pytest.param(["a", "b"], {"a"}, 1.0, id="hit-at-1"),
        pytest.param(["x", "y", "a"], {"a"}, 1 / 3, id="hit-at-3"),
        pytest.param(["x", "y"], {"a"}, 0.0, id="no-hit"),
        pytest.param(["x", "b", "a"], {"a", "b"}, 0.5, id="first-relevant-counts"),
    ],
)
def test_reciprocal_rank(ranked, relevant, expected):
    assert reciprocal_rank(ranked, relevant) == pytest.approx(expected)


def test_recall_rejects_empty_relevant_and_bad_k():
    with pytest.raises(ValueError, match="relevant"):
        recall_at_k(["a"], set(), 10)
    with pytest.raises(ValueError, match="k must"):
        recall_at_k(["a"], {"a"}, 0)


def test_aggregate_and_groups():
    scores = [
        QueryScore(1.0, 1.0, "fr", "specs"),
        QueryScore(0.5, 0.5, "fr", "vague"),
        QueryScore(0.0, 0.0, "en", "specs"),
    ]
    total = aggregate(scores)
    assert (total.count, total.recall, total.mrr) == (3, pytest.approx(0.5), pytest.approx(0.5))
    by_lang = aggregate_by(scores, "lang")
    assert list(by_lang) == ["en", "fr"]
    assert by_lang["fr"].recall == pytest.approx(0.75)
    assert aggregate([]).count == 0


def test_percentile_nearest_rank():
    values = list(range(1, 21))
    assert percentile(values, 95) == 19
    assert percentile(values, 50) == 10
    assert percentile([], 95) == 0.0


# --- fixture integrity ----------------------------------------------------------

FORBIDDEN = ("price", "prix", "url", "availab", "currency", "link", "http")


def _all_keys(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield str(key)
            yield from _all_keys(value)
    elif isinstance(node, list):
        for item in node:
            yield from _all_keys(item)


@pytest.fixture(scope="module")
def raw_products():
    return json.loads((bench.DATA_DIR / "products.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def raw_queries():
    return json.loads((bench.DATA_DIR / "queries.json").read_text(encoding="utf-8"))


def test_fixture_sizes_and_languages(raw_products, raw_queries):
    assert 55 <= len(raw_products) <= 65
    assert len(raw_queries) == 30
    langs = {q["lang"] for q in raw_queries}
    assert langs == {"fr", "en", "ar"}
    assert {q["kind"] for q in raw_queries} == {"specs", "vague", "exact"}
    assert sum(q["lang"] == "ar" for q in raw_queries) >= 4


def test_fixture_keys_are_unique_and_relevance_points_to_real_products(
    raw_products, raw_queries
):
    keys = [p["key"] for p in raw_products]
    assert len(keys) == len(set(keys))
    ids = [q["id"] for q in raw_queries]
    assert len(ids) == len(set(ids))
    known = set(keys)
    for query in raw_queries:
        assert 1 <= len(query["relevant"]) <= 5, query["id"]
        assert len(query["relevant"]) == len(set(query["relevant"])), query["id"]
        assert set(query["relevant"]) <= known, query["id"]


def test_fixture_has_no_price_url_or_availability(raw_products, raw_queries):
    for name, raw in (("products", raw_products), ("queries", raw_queries)):
        for key in _all_keys(raw):
            assert not any(word in key.casefold() for word in FORBIDDEN), (name, key)
    for path in bench.DATA_DIR.glob("*.json"):
        assert "http" not in path.read_text(encoding="utf-8").casefold()
    for product in raw_products:
        assert set(product) == {
            "key", "name", "brand", "category", "description", "specifications",
        }  # fmt: skip


def test_fixture_categories_come_from_the_seed_catalog(raw_products):
    from scripts.seed_catalog import CATEGORIES

    assert {p["category"] for p in raw_products} <= set(CATEGORIES)


def test_fixture_loads_and_enough_products_get_description_chunks():
    products = bench.load_products()
    with_description_chunks = [
        p
        for p in products
        if any(c.chunk_type == ChunkType.DESCRIPTION for c in bench.product_chunks(p))
    ]
    assert len(with_description_chunks) >= 8
    assert all(q.relevant for q in bench.load_queries())


# --- variants and ranking ---------------------------------------------------------


def test_variant_texts_shapes():
    products = bench.load_products()
    names = bench.variant_texts(products, "names")
    identity = bench.variant_texts(products, "identity")
    everything = bench.variant_texts(products, "all_chunks")
    assert len(names) == len(identity) == len(products)
    assert len(everything) > len(identity)
    first = products[0]
    assert names[0] == (first.key, f"{first.brand} {first.name}")
    assert identity[0][1] == bench.product_chunks(first)[0].text
    assert [t for k, t in everything if k == first.key] == [
        c.text for c in bench.product_chunks(first)
    ]
    with pytest.raises(ValueError, match="unknown variant"):
        bench.variant_texts(products, "nope")


def test_product_score_is_best_plus_a_tenth_of_second_best():
    scores = bench.product_scores([("a", 0.9), ("a", 0.5), ("a", 0.1), ("b", 0.8)])
    assert scores["a"] == pytest.approx(0.9 + 0.1 * 0.5)
    assert scores["b"] == pytest.approx(0.8)  # one chunk: no second best


def test_second_chunk_can_change_the_order():
    # "a" has the best single chunk (cosine 1.0) but "b" has two good ones
    # (0.99 and 0.9): 0.99 + 0.1 x 0.9 = 1.08 beats 1.0.
    vectors = [[1.0, 0.0], [0.99, 0.141], [0.9, 0.436]]
    assert bench.rank_products([1.0, 0.0], ["a", "b", "b"], vectors) == ["b", "a"]
    assert bench.rank_products([1.0, 0.0], ["a", "b"], vectors[:2]) == ["a", "b"]


@pytest.mark.parametrize("variant", ["identity", "all_chunks"])
def test_query_equal_to_an_identity_chunk_ranks_that_product_first(variant):
    products = bench.load_products()
    embedder = FakeEmbedder()
    pairs = bench.variant_texts(products, variant)
    keys = [k for k, _ in pairs]
    vectors = embedder.embed_passages([t for _, t in pairs])
    for product in products[:15]:
        identity_text = bench.product_chunks(product)[0].text
        ranked = bench.rank_products(embedder.embed_query(identity_text), keys, vectors)
        assert ranked[0] == product.key
        assert len(ranked) == len(products)


# --- command line -------------------------------------------------------------------


def test_cli_fake_writes_report(tmp_path, capsys):
    output = tmp_path / "report.md"
    assert bench.main(["--embedder", "fake", "--output", str(output)]) == 0
    report = output.read_text(encoding="utf-8")
    assert "| Model | Dim | Variant |" in report
    for model in bench.DEFAULT_MODELS.split(","):
        for variant in bench.VARIANTS:
            assert f"| {model} |" in report
            assert f"| {variant} |" in report
    assert "60 products, 30 queries" in report
    assert "meaningless" in report or "mean nothing" in report
    assert "## Decision" in report
    assert "| fr | en | ar | specs | vague | exact |" in report
    assert "None." in report
    assert "Recall@10" in capsys.readouterr().out


def test_cli_reports_a_model_that_fails_and_continues(tmp_path, capsys):
    def factory(name: str):
        if "bge-m3" in name:
            raise RuntimeError("unsupported model")
        return FakeEmbedder(model_name=name)

    output = tmp_path / "report.md"
    models = "intfloat/multilingual-e5-small,BAAI/bge-m3"
    assert bench.main(["--models", models, "--output", str(output)], embedder_factory=factory) == 0
    report = output.read_text(encoding="utf-8")
    assert "**FAILED** `BAAI/bge-m3`: RuntimeError: unsupported model" in report
    assert "multilingual-e5-large" in report  # the suggested rerun
    assert "| intfloat/multilingual-e5-small |" in report
    assert "| BAAI/bge-m3 |" not in report
    assert "FAILED BAAI/bge-m3" in capsys.readouterr().err


def test_cli_exits_1_when_no_model_runs(tmp_path):
    def factory(name: str):
        raise ImportError("fastembed is not installed")

    output = tmp_path / "report.md"
    assert bench.main(["--output", str(output)], embedder_factory=factory) == 1
    assert not output.exists()  # a report made only of failures must not replace the template


def test_cli_custom_models_and_default_output_location(tmp_path):
    output = tmp_path / "nested" / "report.md"
    argv = ["--embedder", "fake", "--models", "m-one", "--output", str(output)]
    assert bench.main(argv) == 0
    assert "| m-one |" in output.read_text(encoding="utf-8")
    assert bench.DEFAULT_OUTPUT.name == "embedding-benchmark.md"
    assert bench.DEFAULT_OUTPUT.parent.name == "docs"
