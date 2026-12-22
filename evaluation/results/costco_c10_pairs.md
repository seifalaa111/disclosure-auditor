# Results: costco (c10)

Export commit e0cc838+uncommitted engine changes; runs 52 (capital_returns), 53 (debt).

Items scored 125: 103 pairs, 22 one-sided. Labelled items 128; labelled but not produced by these runs 3; produced but never labelled 0.

Alignment precision 1.00 (0 of 103 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 80 | 84 | 0.95 | 1.00 | 0.98 |
| change | 23 | 19 | 1.00 | 0.83 | 0.90 |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 0 | n/a | n/a | n/a |
| insufficient | 0 | 0 | n/a | n/a | n/a |

Pair accuracy 0.96. Surfacing (shown by default vs worth surfacing): precision 1.00, recall 0.83, F1 0.90.

Confusion (gold rows, predicted columns): {"change": {"change": 19, "same": 4}, "same": {"same": 80}}

One-sided: {"flagged": 5, "flagged_truly_absent": 2, "flagged_truly_absent_not_routine": 0, "flagged_counterpart_changed": 3, "flagged_counterpart_present": 0, "shown_as_changed": 1, "shown_as_changed_truly_changed": 1, "cleared": 16, "cleared_truly_present": 11, "cleared_but_absent": 3, "cleared_but_changed": 2, "gold_absent": 5, "gold_absent_routine": 3, "gold_changed": 6, "gold_present": 11, "absent_precision": 0.4, "absent_recall": 0.4, "present_precision": 0.6875, "changed_recall": 0.6666666666666666}

Shown to the analyst: {"items": 25, "worth_review": 23, "precision": 0.92}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.9611650485436893, "nli_assisted_accuracy": 0.9611650485436893, "nli_scored_pairs": 3}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 24 | 0.79 | 0.83 | 0.81 |
| 2.5% | 21 | 0.90 | 0.83 | 0.86 |
| 5% | 19 | 1.00 | 0.83 | 0.90 |
| 10% | 17 | 1.00 | 0.74 | 0.85 |
| 20% | 10 | 1.00 | 0.43 | 0.61 |

Retrieval precision: {"capital_returns": {"statements": 51, "on_topic": 43, "precision": 0.8431372549019608}, "debt": {"statements": 120, "on_topic": 115, "precision": 0.9583333333333334}}
