# SYNTHETIC case set: results

Commit 01cea18+uncommitted engine changes. 40 cases written by the build agent; controlled inputs, not evidence of accuracy on real filings.


## rules_only

Accuracy 0.55. False alarms (surfaced when not worth surfacing): 2 of 21.

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 9 | 17 | 0.41 | 0.78 | 0.54 |
| change | 6 | 8 | 0.62 | 0.83 | 0.71 |
| contradiction | 6 | 0 | n/a | 0.00 | n/a |
| numerical_inconsistency | 3 | 3 | 1.00 | 1.00 | 1.00 |
| not_comparable | 12 | 8 | 0.88 | 0.58 | 0.70 |
| insufficient | 4 | 0 | n/a | 0.00 | n/a |

| Case type | Correct |
|---|---|
| genuine_contradiction | 0 of 6 |
| legitimate_business_change | 5 of 6 |
| explained_numerical_difference | 6 of 6 |
| non_comparable | 5 of 6 |
| similar_wording_different_meaning | 2 of 6 |
| different_wording_same_meaning | 4 of 6 |
| insufficient_evidence | 0 of 4 |

Confusion (expected rows, predicted columns): {"change": {"change": 5, "not_extracted": 1}, "contradiction": {"not_extracted": 1, "same": 5}, "insufficient": {"change": 1, "not_extracted": 1, "same": 2}, "not_comparable": {"change": 2, "not_comparable": 7, "same": 3}, "numerical_inconsistency": {"numerical_inconsistency": 3}, "same": {"not_comparable": 1, "not_extracted": 1, "same": 7}}

## nli_assisted

Accuracy 0.68. False alarms (surfaced when not worth surfacing): 2 of 21.

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 9 | 12 | 0.58 | 0.78 | 0.67 |
| change | 6 | 8 | 0.62 | 0.83 | 0.71 |
| contradiction | 6 | 5 | 1.00 | 0.83 | 0.91 |
| numerical_inconsistency | 3 | 3 | 1.00 | 1.00 | 1.00 |
| not_comparable | 12 | 8 | 0.88 | 0.58 | 0.70 |
| insufficient | 4 | 0 | n/a | 0.00 | n/a |

| Case type | Correct |
|---|---|
| genuine_contradiction | 5 of 6 |
| legitimate_business_change | 5 of 6 |
| explained_numerical_difference | 6 of 6 |
| non_comparable | 5 of 6 |
| similar_wording_different_meaning | 2 of 6 |
| different_wording_same_meaning | 4 of 6 |
| insufficient_evidence | 0 of 4 |

Confusion (expected rows, predicted columns): {"change": {"change": 5, "not_extracted": 1}, "contradiction": {"contradiction": 5, "not_extracted": 1}, "insufficient": {"change": 1, "not_extracted": 1, "same": 2}, "not_comparable": {"change": 2, "not_comparable": 7, "same": 3}, "numerical_inconsistency": {"numerical_inconsistency": 3}, "same": {"not_comparable": 1, "not_extracted": 1, "same": 7}}

## Disagreements

| Variant | Case | Expected | Predicted | Engine reason |
|---|---|---|---|---|
| rules_only | gen-1 | contradiction | same | Reworded or updated without a material change |
| rules_only | gen-2 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | gen-3 | contradiction | same | Reworded or updated without a material change |
| rules_only | gen-4 | contradiction | same | Reworded or updated without a material change |
| rules_only | gen-5 | contradiction | same | Reworded or updated without a material change |
| rules_only | gen-6 | contradiction | same | Reworded or updated without a material change |
| rules_only | leg-5 | change | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | non-4 | not_comparable | change | Change of +15.0% between as of 2024-12-31 and as of 2025-12-31 |
| rules_only | sim-3 | not_comparable | same | Reworded or updated without a material change |
| rules_only | sim-4 | not_comparable | change | Change of -45.5% between 2024-01-01 to 2024-12-31 and 2025-01-01 to 2025-12-31 |
| rules_only | sim-5 | not_comparable | same | Reworded or updated without a material change |
| rules_only | sim-6 | not_comparable | same | Reworded or updated without a material change |
| rules_only | dif-3 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | dif-4 | same | not_comparable | Figures differ in unit, currency, measurement basis, role or period: no figure with the same unit, basis and role on the other side |
| rules_only | ins-1 | insufficient | change | Change of +25.0% between as of 2024-12-31 and as of 2025-12-31 |
| rules_only | ins-2 | insufficient | same | Reworded or updated without a material change |
| rules_only | ins-3 | insufficient | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | ins-4 | insufficient | same | Reworded or updated without a material change |
| nli_assisted | gen-2 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | leg-5 | change | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | non-4 | not_comparable | change | Change of +15.0% between as of 2024-12-31 and as of 2025-12-31 |
| nli_assisted | sim-3 | not_comparable | same | Reworded or updated without a material change |
| nli_assisted | sim-4 | not_comparable | change | Change of -45.5% between 2024-01-01 to 2024-12-31 and 2025-01-01 to 2025-12-31 |
| nli_assisted | sim-5 | not_comparable | same | Reworded or updated without a material change |
| nli_assisted | sim-6 | not_comparable | same | Reworded or updated without a material change |
| nli_assisted | dif-3 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | dif-4 | same | not_comparable | Figures differ in unit, currency, measurement basis, role or period: no figure with the same unit, basis and role on the other side |
| nli_assisted | ins-1 | insufficient | change | Change of +25.0% between as of 2024-12-31 and as of 2025-12-31 |
| nli_assisted | ins-2 | insufficient | same | Reworded or updated without a material change |
| nli_assisted | ins-3 | insufficient | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | ins-4 | insufficient | same | Reworded or updated without a material change |
