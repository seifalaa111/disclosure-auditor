# Results: starbucks

Export commit 05538c8; runs 30 (debt).

Items scored 102: 58 pairs, 44 one-sided. Labelled items 102; labelled but not produced by these runs 0; produced but never labelled 0.

Alignment precision 1.00 (0 of 58 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 56 | 50 | 1.00 | 0.89 | 0.94 |
| change | 2 | 4 | 0.00 | 0.00 | 0.00 |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 0 | n/a | n/a | n/a |
| insufficient | 0 | 4 | 0.00 | n/a | n/a |

Pair accuracy 0.86. Surfacing (shown by default vs worth surfacing): precision 0.25, recall 1.00, F1 0.40.

Confusion (gold rows, predicted columns): {"change": {"insufficient": 2}, "same": {"same": 50, "change": 4, "insufficient": 2}}

One-sided: {"flagged": 20, "flagged_truly_absent": 16, "flagged_truly_absent_not_routine": 14, "flagged_counterpart_changed": 4, "flagged_counterpart_present": 0, "shown_as_changed": 1, "shown_as_changed_truly_changed": 1, "cleared": 23, "cleared_truly_present": 18, "cleared_but_absent": 3, "cleared_but_changed": 2, "gold_absent": 19, "gold_absent_routine": 5, "gold_changed": 7, "gold_present": 18, "absent_precision": 0.8, "absent_recall": 0.8421052631578947, "present_precision": 0.782608695652174, "changed_recall": 0.7142857142857143}

Shown to the analyst: {"items": 29, "worth_review": 21, "precision": 0.7241379310344828}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.8620689655172413, "nli_assisted_accuracy": 0.8620689655172413, "nli_scored_pairs": 0}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 12 | 0.17 | 1.00 | 0.29 |
| 2.5% | 12 | 0.17 | 1.00 | 0.29 |
| 5% | 8 | 0.25 | 1.00 | 0.40 |
| 10% | 4 | 0.50 | 1.00 | 0.67 |
| 20% | 4 | 0.50 | 1.00 | 0.67 |

Retrieval precision: {"debt": {"statements": 120, "on_topic": 118, "precision": 0.9833333333333333}}
