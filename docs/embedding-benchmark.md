# Embedding benchmark

- Date: 2026-11-17
- Machine: Windows-11-10.0.26200-SP0, Python 3.14.3, AMD64
- Embedder: fastembed
- Dataset: 60 products, 30 queries, texts embedded per variant: names 60, identity 60, all_chunks 142
- Metrics: recall@10 and MRR; latency = query embedding + ranking (ranking is plain Python here, so it is slower than Qdrant).

## Results

| Model | Dim | Variant | Texts | Recall@10 | MRR | Index time (s) | Query median (ms) | Query p95 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| intfloat/multilingual-e5-small | 384 | names | 60 | 0.879 | 0.731 | 0.2 | 8.8 | 12.7 |
| intfloat/multilingual-e5-small | 384 | identity | 60 | 0.976 | 0.950 | 5.0 | 7.6 | 8.5 |
| intfloat/multilingual-e5-small | 384 | all_chunks | 142 | 0.971 | 0.917 | 20.0 | 12.1 | 49.6 |
| intfloat/multilingual-e5-large | 1024 | names | 60 | 0.886 | 0.829 | 3.0 | 64.4 | 98.3 |
| intfloat/multilingual-e5-large | 1024 | identity | 60 | 1.000 | 0.961 | 49.5 | 61.5 | 85.3 |
| intfloat/multilingual-e5-large | 1024 | all_chunks | 142 | 1.000 | 0.957 | 115.6 | 62.6 | 84.9 |

## Recall@10 by language and by kind of query

| Model | Variant | fr | en | ar | specs | vague | exact |
| --- | --- | --- | --- | --- | --- | --- | --- |
| intfloat/multilingual-e5-small | names | 0.869 | 0.933 | 0.800 | 0.944 | 0.753 | 1.000 |
| intfloat/multilingual-e5-small | identity | 0.951 | 1.000 | 1.000 | 0.972 | 0.967 | 1.000 |
| intfloat/multilingual-e5-small | all_chunks | 0.964 | 0.967 | 1.000 | 0.972 | 0.956 | 1.000 |
| intfloat/multilingual-e5-large | names | 0.938 | 0.850 | 0.800 | 0.931 | 0.783 | 1.000 |
| intfloat/multilingual-e5-large | identity | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| intfloat/multilingual-e5-large | all_chunks | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |

Queries per language: fr 15, en 10, ar 5. Per kind: specs 12, vague 12, exact 6.

## Failed models

None.

## Decision

To fill in by the team: chosen model, chosen variant, why (quality, latency near 1 s for instant results, download size), date.
