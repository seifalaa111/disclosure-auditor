# Retrieval: keyword only and meaning only against hybrid

Pool built at b6dad84, top 20 per system, blind labels. Pooled recall counts relevant statements found by any of the three systems.

## Mean over the pools

| System | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |
|---|---|---|---|---|---|
| hybrid (product) | 0.95 | 0.97 | 0.94 | 0.83 | 0.96 |
| keyword only (BM25) | 1.00 | 1.00 | 0.87 | 0.79 | 0.93 |
| meaning only (dense) | 0.95 | 0.93 | 0.88 | 0.82 | 0.93 |

## Filing 78, debt (27 relevant in the pool)

| System | Returned | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |
|---|---|---|---|---|---|---|
| hybrid (product) | 20 | 0.80 | 0.90 | 0.95 | 0.70 | 0.93 |
| keyword only (BM25) | 20 | 1.00 | 1.00 | 0.85 | 0.63 | 0.90 |
| meaning only (dense) | 20 | 0.80 | 0.90 | 0.95 | 0.70 | 0.86 |

## Filing 358, debt (22 relevant in the pool)

| System | Returned | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |
|---|---|---|---|---|---|---|
| hybrid (product) | 20 | 1.00 | 1.00 | 0.95 | 0.86 | 0.96 |
| keyword only (BM25) | 20 | 1.00 | 1.00 | 0.75 | 0.68 | 0.83 |
| meaning only (dense) | 20 | 1.00 | 1.00 | 0.90 | 0.82 | 0.93 |

## Filing 382, debt (24 relevant in the pool)

| System | Returned | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |
|---|---|---|---|---|---|---|
| hybrid (product) | 20 | 1.00 | 1.00 | 1.00 | 0.83 | 1.00 |
| keyword only (BM25) | 20 | 1.00 | 1.00 | 1.00 | 0.83 | 1.00 |
| meaning only (dense) | 20 | 1.00 | 1.00 | 1.00 | 0.83 | 1.00 |

## Filing 78, capital_returns (14 relevant in the pool)

| System | Returned | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |
|---|---|---|---|---|---|---|
| hybrid (product) | 15 | 1.00 | 1.00 | 0.87 | 0.93 | 0.95 |
| keyword only (BM25) | 16 | 1.00 | 1.00 | 0.88 | 1.00 | 1.00 |
| meaning only (dense) | 20 | 1.00 | 0.80 | 0.65 | 0.93 | 0.93 |
