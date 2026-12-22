# Results: starbucks (c10)

Export commit e0cc838+uncommitted engine changes; runs 55 (debt).

Items scored 102: 58 pairs, 44 one-sided. Labelled items 102; labelled but not produced by these runs 0; produced but never labelled 0.

Alignment precision 1.00 (0 of 58 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 56 | 54 | 1.00 | 0.96 | 0.98 |
| change | 2 | 0 | n/a | 0.00 | n/a |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 0 | n/a | n/a | n/a |
| insufficient | 0 | 4 | 0.00 | n/a | n/a |

Pair accuracy 0.93. Surfacing (shown by default vs worth surfacing): precision 0.50, recall 1.00, F1 0.67.

Confusion (gold rows, predicted columns): {"change": {"insufficient": 2}, "same": {"same": 54, "insufficient": 2}}

One-sided: {"flagged": 20, "flagged_truly_absent": 16, "flagged_truly_absent_not_routine": 14, "flagged_counterpart_changed": 4, "flagged_counterpart_present": 0, "shown_as_changed": 0, "shown_as_changed_truly_changed": 0, "cleared": 24, "cleared_truly_present": 18, "cleared_but_absent": 3, "cleared_but_changed": 3, "gold_absent": 19, "gold_absent_routine": 5, "gold_changed": 7, "gold_present": 18, "absent_precision": 0.8, "absent_recall": 0.8421052631578947, "present_precision": 0.75, "changed_recall": 0.5714285714285714}

Shown to the analyst: {"items": 24, "worth_review": 20, "precision": 0.8333333333333334}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.9310344827586207, "nli_assisted_accuracy": 0.9310344827586207, "nli_scored_pairs": 0}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 4 | 0.50 | 1.00 | 0.67 |
| 2.5% | 4 | 0.50 | 1.00 | 0.67 |
| 5% | 4 | 0.50 | 1.00 | 0.67 |
| 10% | 4 | 0.50 | 1.00 | 0.67 |
| 20% | 4 | 0.50 | 1.00 | 0.67 |

Retrieval precision: {"debt": {"statements": 120, "on_topic": 118, "precision": 0.9833333333333333}}
