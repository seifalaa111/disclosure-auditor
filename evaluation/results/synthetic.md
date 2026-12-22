# SYNTHETIC case set: results

Commit 4a49859. 40 cases written by the build agent; controlled inputs, not evidence of accuracy on real filings.


## rules_only

Accuracy 0.42. False alarms (surfaced when not worth surfacing): 1 of 21.

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 9 | 10 | 0.50 | 0.56 | 0.53 |
| change | 6 | 6 | 0.67 | 0.67 | 0.67 |
| contradiction | 6 | 0 | n/a | 0.00 | n/a |
| numerical_inconsistency | 3 | 2 | 1.00 | 0.67 | 0.80 |
| not_comparable | 12 | 7 | 0.86 | 0.50 | 0.63 |
| insufficient | 4 | 0 | n/a | 0.00 | n/a |

| Case type | Correct |
|---|---|
| genuine_contradiction | 0 of 6 |
| legitimate_business_change | 4 of 6 |
| explained_numerical_difference | 4 of 6 |
| non_comparable | 4 of 6 |
| similar_wording_different_meaning | 2 of 6 |
| different_wording_same_meaning | 3 of 6 |
| insufficient_evidence | 0 of 4 |

Confusion (expected rows, predicted columns): {"change": {"change": 4, "not_extracted": 2}, "contradiction": {"not_extracted": 4, "same": 2}, "insufficient": {"change": 1, "not_extracted": 1, "same": 2}, "not_comparable": {"change": 1, "not_comparable": 6, "not_extracted": 4, "same": 1}, "numerical_inconsistency": {"not_extracted": 1, "numerical_inconsistency": 2}, "same": {"not_comparable": 1, "not_extracted": 3, "same": 5}}

## nli_assisted

Accuracy 0.47. False alarms (surfaced when not worth surfacing): 1 of 21.

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 9 | 8 | 0.62 | 0.56 | 0.59 |
| change | 6 | 6 | 0.67 | 0.67 | 0.67 |
| contradiction | 6 | 2 | 1.00 | 0.33 | 0.50 |
| numerical_inconsistency | 3 | 2 | 1.00 | 0.67 | 0.80 |
| not_comparable | 12 | 7 | 0.86 | 0.50 | 0.63 |
| insufficient | 4 | 0 | n/a | 0.00 | n/a |

| Case type | Correct |
|---|---|
| genuine_contradiction | 2 of 6 |
| legitimate_business_change | 4 of 6 |
| explained_numerical_difference | 4 of 6 |
| non_comparable | 4 of 6 |
| similar_wording_different_meaning | 2 of 6 |
| different_wording_same_meaning | 3 of 6 |
| insufficient_evidence | 0 of 4 |

Confusion (expected rows, predicted columns): {"change": {"change": 4, "not_extracted": 2}, "contradiction": {"contradiction": 2, "not_extracted": 4}, "insufficient": {"change": 1, "not_extracted": 1, "same": 2}, "not_comparable": {"change": 1, "not_comparable": 6, "not_extracted": 4, "same": 1}, "numerical_inconsistency": {"not_extracted": 1, "numerical_inconsistency": 2}, "same": {"not_comparable": 1, "not_extracted": 3, "same": 5}}

## Disagreements

| Variant | Case | Expected | Predicted | Engine reason |
|---|---|---|---|---|
| rules_only | gen-1 | contradiction | same | Reworded or updated without a material change |
| rules_only | gen-2 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | gen-3 | contradiction | same | Reworded or updated without a material change |
| rules_only | gen-4 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | gen-5 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | gen-6 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | leg-4 | change | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | leg-5 | change | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | exp-1 | numerical_inconsistency | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | exp-6 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | non-2 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | non-4 | not_comparable | change | Change of +15.0% between as of 2024-12-31 and as of 2025-12-31 |
| rules_only | sim-3 | not_comparable | same | Reworded or updated without a material change |
| rules_only | sim-4 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | sim-5 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | sim-6 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | dif-3 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | dif-4 | same | not_comparable | Figures differ in unit, currency, measurement basis, role or period: no figure with the same unit, basis and role on the other side |
| rules_only | dif-5 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | ins-1 | insufficient | change | Change of +25.0% between as of 2024-12-31 and as of 2025-12-31 |
| rules_only | ins-2 | insufficient | same | Reworded or updated without a material change |
| rules_only | ins-3 | insufficient | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| rules_only | ins-4 | insufficient | same | Reworded or updated without a material change |
| nli_assisted | gen-2 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | gen-4 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | gen-5 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | gen-6 | contradiction | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | leg-4 | change | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | leg-5 | change | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | exp-1 | numerical_inconsistency | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | exp-6 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | non-2 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | non-4 | not_comparable | change | Change of +15.0% between as of 2024-12-31 and as of 2025-12-31 |
| nli_assisted | sim-3 | not_comparable | same | Reworded or updated without a material change |
| nli_assisted | sim-4 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | sim-5 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | sim-6 | not_comparable | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | dif-3 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | dif-4 | same | not_comparable | Figures differ in unit, currency, measurement basis, role or period: no figure with the same unit, basis and role on the other side |
| nli_assisted | dif-5 | same | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | ins-1 | insufficient | change | Change of +25.0% between as of 2024-12-31 and as of 2025-12-31 |
| nli_assisted | ins-2 | insufficient | same | Reworded or updated without a material change |
| nli_assisted | ins-3 | insufficient | not_extracted | a statement was not extracted as a claim, so no pair would be formed |
| nli_assisted | ins-4 | insufficient | same | Reworded or updated without a material change |
