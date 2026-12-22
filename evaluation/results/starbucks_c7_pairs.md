# Results: starbucks (c7)

Export commit f74072f; runs 42 (debt).

Items scored 88: 56 pairs, 32 one-sided. Labelled items 102; labelled but not produced by these runs 14; produced but never labelled 10.

Alignment precision 1.00 (0 of 56 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 55 | 54 | 1.00 | 0.98 | 0.99 |
| change | 1 | 0 | n/a | 0.00 | n/a |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 0 | n/a | n/a | n/a |
| insufficient | 0 | 2 | 0.00 | n/a | n/a |

Pair accuracy 0.96. Surfacing (shown by default vs worth surfacing): precision 0.50, recall 1.00, F1 0.67.

Confusion (gold rows, predicted columns): {"change": {"insufficient": 1}, "same": {"same": 54, "insufficient": 1}}

One-sided: {"flagged": 19, "flagged_truly_absent": 15, "flagged_truly_absent_not_routine": 14, "flagged_counterpart_changed": 4, "flagged_counterpart_present": 0, "shown_as_changed": 0, "shown_as_changed_truly_changed": 0, "cleared": 13, "cleared_truly_present": 9, "cleared_but_absent": 3, "cleared_but_changed": 1, "gold_absent": 18, "gold_absent_routine": 4, "gold_changed": 5, "gold_present": 9, "absent_precision": 0.7894736842105263, "absent_recall": 0.8333333333333334, "present_precision": 0.6923076923076923, "changed_recall": 0.8}

Shown to the analyst: {"items": 21, "worth_review": 19, "precision": 0.9047619047619048}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.9642857142857143, "nli_assisted_accuracy": 0.9642857142857143, "nli_scored_pairs": 0}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 2 | 0.50 | 1.00 | 0.67 |
| 2.5% | 2 | 0.50 | 1.00 | 0.67 |
| 5% | 2 | 0.50 | 1.00 | 0.67 |
| 10% | 2 | 0.50 | 1.00 | 0.67 |
| 20% | 2 | 0.50 | 1.00 | 0.67 |

Retrieval precision: {"debt": {"statements": 109, "on_topic": 108, "precision": 0.9908256880733946}}
