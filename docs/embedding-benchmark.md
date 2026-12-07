# Embedding benchmark

Short benchmark (M4-10, issue #21) to choose the final local embedding model
(doc 06, sections 3 and 9). The command below overwrites this file with the real
results; the team then fills in the **Decision** section.

## How to run

Windows PowerShell, from the repository root:

```powershell
cd backend
pip install -r requirements-ml.txt
python -m scripts.benchmark_embeddings
```

- The first run downloads the models: about 1 GB for
  `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`, a few hundred MB for
  `intfloat/multilingual-e5-small`. Later runs reuse the cache.
- Everything runs in memory (no Postgres data, no Qdrant). Nothing is written but this report.
- The test set is in `backend/scripts/benchmark_data/`: about 60 products and 30 queries
  (French, English, a few Arabic; specs, vague and exact-name queries). It has no prices and
  is never written to the database.
- Options: `--models a,b` (comma-separated), `--output path.md`, `--embedder fake`
  (dry run, no download, meaningless numbers).
- A model that cannot be loaded is reported as FAILED and the run continues. If no model
  runs, the command exits with code 1 and does not touch this file.
- `BAAI/bge-m3` (doc 06's other candidate) is not supported by fastembed, so it is no longer
  in the default list. `intfloat/multilingual-e5-large` (1024 dimensions, 2.2 GB) can be
  added with `--models`.

## What is measured

For each model and each variant: `names` (brand + name only), `identity` (identity chunk),
`all_chunks` (identity + specs + description chunks; product score = best chunk + 0.1 x
second best chunk, doc 06 section 5.4):

- recall@10 and MRR over the 30 queries, also per language and per kind of query;
- time to embed the catalog, and median / p95 query latency (query embedding + ranking).
  Instant results should stay near 1 s. Ranking is plain Python in this benchmark, so it is
  slower than Qdrant: compare models with each other, not with the final latency.

## Results

Not run yet.

## Decision

**2026-12-03: `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`** (768 dimensions,
about 1 GB, no prefixes), chosen by the team over `intfloat/multilingual-e5-small`
(384 dimensions), which was the default but was never benchmarked.

- Why: a larger multilingual model (French, English, Arabic) that fastembed runs on CPU,
  at half the size of `multilingual-e5-large`. The Qdrant-branded fastembed models
  (`Qdrant/stella-*`, `Qdrant/constella-*`) are English-only, which does not fit the
  French shop texts.
- Variant: `all_chunks` (identity + specs + description), as already indexed.
- Switching rebuilds the collections: `python -m scripts.index_catalog --recreate`.
- The raw similarity floor of the score (`MIN_RAW_SIMILARITY`, `app/scoring/engine.py`) is
  model-dependent; it starts at 0.45 for this model.
- To do: run the benchmark above and paste the results, to confirm the choice with numbers.
