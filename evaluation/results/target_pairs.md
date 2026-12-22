# Results: target

Export commit ef995b1; runs 27 (debt).

Items scored 68: 54 pairs, 14 one-sided. Labelled items 68; labelled but not produced by these runs 0; produced but never labelled 0.

Alignment precision 1.00 (0 of 54 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 48 | 51 | 0.94 | 1.00 | 0.97 |
| change | 6 | 0 | n/a | 0.00 | n/a |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 1 | 0.00 | n/a | n/a |
| insufficient | 0 | 2 | 0.00 | n/a | n/a |

Pair accuracy 0.89. Surfacing (shown by default vs worth surfacing): precision 1.00, recall 0.33, F1 0.50.

Confusion (gold rows, predicted columns): {"change": {"insufficient": 2, "same": 3, "not_comparable": 1}, "same": {"same": 48}}

One-sided: {"flagged": 5, "flagged_truly_absent": 2, "flagged_truly_absent_not_routine": 0, "flagged_counterpart_changed": 2, "flagged_counterpart_present": 1, "shown_as_changed": 0, "shown_as_changed_truly_changed": 0, "cleared": 9, "cleared_truly_present": 2, "cleared_but_absent": 3, "cleared_but_changed": 4, "gold_absent": 5, "gold_absent_routine": 5, "gold_changed": 6, "gold_present": 3, "absent_precision": 0.4, "absent_recall": 0.4, "present_precision": 0.2222222222222222, "changed_recall": 0.3333333333333333}

Shown to the analyst: {"items": 7, "worth_review": 4, "precision": 0.5714285714285714}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.8888888888888888, "nli_assisted_accuracy": 0.8888888888888888, "nli_scored_pairs": 4}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 2 | 1.00 | 0.33 | 0.50 |
| 2.5% | 2 | 1.00 | 0.33 | 0.50 |
| 5% | 2 | 1.00 | 0.33 | 0.50 |
| 10% | 2 | 1.00 | 0.33 | 0.50 |
| 20% | 2 | 1.00 | 0.33 | 0.50 |

Retrieval precision: {"debt": {"statements": 94, "on_topic": 85, "precision": 0.9042553191489362}}
