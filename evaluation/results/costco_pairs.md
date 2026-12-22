# Results: costco

Export commit e0feafd; runs 25 (capital_returns), 26 (debt).

Items scored 115: 93 pairs, 22 one-sided. Labelled items 115; labelled but not produced by these runs 0; produced but never labelled 0.

Alignment precision 1.00 (0 of 93 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 71 | 71 | 0.94 | 0.94 | 0.94 |
| change | 22 | 16 | 0.94 | 0.68 | 0.79 |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 6 | 0.00 | n/a | n/a |
| insufficient | 0 | 0 | n/a | n/a | n/a |

Pair accuracy 0.88. Surfacing (shown by default vs worth surfacing): precision 0.94, recall 0.68, F1 0.79.

Confusion (gold rows, predicted columns): {"change": {"not_comparable": 3, "same": 4, "change": 15}, "same": {"same": 67, "change": 1, "not_comparable": 3}}

One-sided: {"flagged": 4, "flagged_truly_absent": 1, "flagged_truly_absent_not_routine": 0, "flagged_counterpart_changed": 3, "flagged_counterpart_present": 0, "shown_as_changed": 0, "shown_as_changed_truly_changed": 0, "cleared": 18, "cleared_truly_present": 11, "cleared_but_absent": 4, "cleared_but_changed": 3, "gold_absent": 5, "gold_absent_routine": 3, "gold_changed": 6, "gold_present": 11, "absent_precision": 0.25, "absent_recall": 0.2, "present_precision": 0.6111111111111112, "changed_recall": 0.5}

Shown to the analyst: {"items": 20, "worth_review": 18, "precision": 0.9}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.8817204301075269, "nli_assisted_accuracy": 0.8817204301075269, "nli_scored_pairs": 3}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 19 | 0.79 | 0.68 | 0.73 |
| 2.5% | 16 | 0.94 | 0.68 | 0.79 |
| 5% | 16 | 0.94 | 0.68 | 0.79 |
| 10% | 14 | 0.93 | 0.59 | 0.72 |
| 20% | 8 | 0.88 | 0.32 | 0.47 |

Retrieval precision: {"capital_returns": {"statements": 36, "on_topic": 28, "precision": 0.7777777777777778}, "debt": {"statements": 120, "on_topic": 112, "precision": 0.9333333333333333}}
