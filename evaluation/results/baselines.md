# Baselines against the engine

Commit b6dad84. Same labelled items and scoring as score_pairs.py. B3 threshold fixed at cosine 0.95 before scoring.


## costco (93 pairs, gold {"change": 22, "same": 71})

| System | Pair accuracy | Surfaced | Surfacing precision | Surfacing recall | F1 |
|---|---|---|---|---|---|
| B0 majority | 0.76 | 0 | n/a | 0.00 | n/a |
| B1 text diff | 0.78 | 42 | 0.52 | 1.00 | 0.69 |
| B2 figure diff | 0.92 | 27 | 0.78 | 0.95 | 0.86 |
| B3 embedding | 0.73 | 17 | 0.41 | 0.32 | 0.36 |
| Engine, held-out | 0.88 | 16 | 0.94 | 0.68 | 0.79 |
| Engine, c8 (development) | 0.96 | 17 | 1.00 | 0.81 | 0.89 |

One-sided (22 items, gold {"absent": 5, "changed": 6, "present": 11}):

| System | Flagged absent | Absent precision | Absent recall | Accuracy |
|---|---|---|---|---|
| B4 exact match | 15 | 0.33 | 1.00 | 0.55 |
| Engine, held-out | 4 | 0.25 | 0.20 | 0.55 |
| Engine, c8 (development) | 5 | 0.40 | 0.40 | 0.62 |

## target (54 pairs, gold {"change": 6, "same": 48})

| System | Pair accuracy | Surfaced | Surfacing precision | Surfacing recall | F1 |
|---|---|---|---|---|---|
| B0 majority | 0.89 | 0 | n/a | 0.00 | n/a |
| B1 text diff | 0.74 | 20 | 0.30 | 1.00 | 0.46 |
| B2 figure diff | 0.94 | 5 | 0.80 | 0.67 | 0.73 |
| B3 embedding | 0.87 | 7 | 0.43 | 0.50 | 0.46 |
| Engine, held-out | 0.89 | 2 | 1.00 | 0.33 | 0.50 |
| Engine, c8 (development) | 0.93 | 4 | 1.00 | 0.67 | 0.80 |

One-sided (14 items, gold {"absent": 5, "changed": 6, "present": 3}):

| System | Flagged absent | Absent precision | Absent recall | Accuracy |
|---|---|---|---|---|
| B4 exact match | 14 | 0.36 | 1.00 | 0.36 |
| Engine, held-out | 5 | 0.40 | 0.40 | 0.29 |
| Engine, c8 (development) | 5 | 0.40 | 0.40 | 0.21 |

## starbucks (58 pairs, gold {"change": 2, "same": 56})

| System | Pair accuracy | Surfaced | Surfacing precision | Surfacing recall | F1 |
|---|---|---|---|---|---|
| B0 majority | 0.97 | 0 | n/a | 0.00 | n/a |
| B1 text diff | 0.50 | 31 | 0.06 | 1.00 | 0.12 |
| B2 figure diff | 0.83 | 12 | 0.17 | 1.00 | 0.29 |
| B3 embedding | 0.83 | 12 | 0.17 | 1.00 | 0.29 |
| Engine, held-out | 0.86 | 8 | 0.25 | 1.00 | 0.40 |
| Engine, c8 (development) | 0.93 | 4 | 0.50 | 1.00 | 0.67 |

One-sided (44 items, gold {"absent": 19, "changed": 7, "present": 18}):

| System | Flagged absent | Absent precision | Absent recall | Accuracy |
|---|---|---|---|---|
| B4 exact match | 35 | 0.54 | 1.00 | 0.64 |
| Engine, held-out | 20 | 0.80 | 0.84 | 0.80 |
| Engine, c8 (development) | 20 | 0.80 | 0.84 | 0.77 |
