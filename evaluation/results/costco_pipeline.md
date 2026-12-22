# costco: pipeline measurements

Commit e30962c, extractor c8, runs 43, 44.

## Numeric fidelity

390 figures in 1469 claims. Provenance exact (document text at the offsets equals the figure): 390 of 390 (1.00). Linked to an inline XBRL fact: 114; value agrees within rounding: 29 (0.25); differs only by the document's stated scale (a figure written as $953 under an "in millions" heading, stored as written): 85; agrees once that scale is applied: 1.00; currency agrees: 114.

## Evidence coverage

33 findings {"material_change": 31, "omission": 2}. Evidence for every side the category needs: 33 (1.00); all quotes verified: 33 (1.00); quotes equal to the document text at their offsets when re-read: 68 of 68 (1.00).

## Retrieval recall (keyword reference set, not human-labelled)

| Run | Topic | Filing | Reference sentences | Extracted as claims | Retrieved | Recall |
|---|---|---|---|---|---|---|
| 43 | capital_returns | 94 | 29 | 22 | 19 | 0.66 |
| 43 | capital_returns | 86 | 25 | 20 | 17 | 0.68 |
| 43 | capital_returns | 78 | 23 | 18 | 15 | 0.65 |
| 44 | debt | 94 | 33 | 31 | 30 | 0.91 |
| 44 | debt | 86 | 37 | 35 | 34 | 0.92 |
| 44 | debt | 78 | 37 | 35 | 34 | 0.92 |
