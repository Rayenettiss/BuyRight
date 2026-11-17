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

- The first run downloads the models from Hugging Face: a few hundred MB for
  `intfloat/multilingual-e5-small`, about 2 GB for `BAAI/bge-m3`. Later runs reuse the cache.
- Everything runs in memory (no Postgres data, no Qdrant). Nothing is written but this report.
- The test set is in `backend/scripts/benchmark_data/`: about 60 products and 30 queries
  (French, English, a few Arabic; specs, vague and exact-name queries). It has no prices and
  is never written to the database.
- Options: `--models a,b` (comma-separated), `--output path.md`, `--embedder fake`
  (dry run, no download, meaningless numbers).
- A model that cannot be loaded is reported as FAILED and the run continues. If no model
  runs, the command exits with code 1 and does not touch this file.
- `BAAI/bge-m3` may not load as a dense model in fastembed. If it fails, rerun with
  `--models intfloat/multilingual-e5-small,intfloat/multilingual-e5-large`.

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

To fill in by the team after the real run: chosen model, chosen variant, why, date.
