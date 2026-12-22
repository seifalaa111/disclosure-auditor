# Results: target (c10)

Export commit e0cc838+uncommitted engine changes; runs 54 (debt).

Items scored 68: 54 pairs, 14 one-sided. Labelled items 68; labelled but not produced by these runs 0; produced but never labelled 0.

Alignment precision 1.00 (0 of 54 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 48 | 49 | 0.98 | 1.00 | 0.99 |
| change | 6 | 2 | 1.00 | 0.33 | 0.50 |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 1 | 0.00 | n/a | n/a |
| insufficient | 0 | 2 | 0.00 | n/a | n/a |

Pair accuracy 0.93. Surfacing (shown by default vs worth surfacing): precision 1.00, recall 0.67, F1 0.80.

Confusion (gold rows, predicted columns): {"change": {"insufficient": 2, "change": 2, "not_comparable": 1, "same": 1}, "same": {"same": 48}}

One-sided: {"flagged": 5, "flagged_truly_absent": 2, "flagged_truly_absent_not_routine": 0, "flagged_counterpart_changed": 2, "flagged_counterpart_present": 1, "shown_as_changed": 3, "shown_as_changed_truly_changed": 0, "cleared": 6, "cleared_truly_present": 1, "cleared_but_absent": 1, "cleared_but_changed": 4, "gold_absent": 5, "gold_absent_routine": 5, "gold_changed": 6, "gold_present": 3, "absent_precision": 0.4, "absent_recall": 0.4, "present_precision": 0.16666666666666666, "changed_recall": 0.3333333333333333}

Shown to the analyst: {"items": 12, "worth_review": 6, "precision": 0.5}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.9259259259259259, "nli_assisted_accuracy": 0.9259259259259259, "nli_scored_pairs": 4}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 4 | 1.00 | 0.67 | 0.80 |
| 2.5% | 4 | 1.00 | 0.67 | 0.80 |
| 5% | 4 | 1.00 | 0.67 | 0.80 |
| 10% | 4 | 1.00 | 0.67 | 0.80 |
| 20% | 4 | 1.00 | 0.67 | 0.80 |

Retrieval precision: {"debt": {"statements": 94, "on_topic": 85, "precision": 0.9042553191489362}}
