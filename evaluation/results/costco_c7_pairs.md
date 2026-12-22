# Results: costco (c7)

Export commit f74072f; runs 39 (capital_returns), 40 (debt).

Items scored 112: 91 pairs, 21 one-sided. Labelled items 115; labelled but not produced by these runs 3; produced but never labelled 13.

Alignment precision 1.00 (0 of 91 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 70 | 74 | 0.95 | 1.00 | 0.97 |
| change | 21 | 17 | 1.00 | 0.81 | 0.89 |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 0 | n/a | n/a | n/a |
| insufficient | 0 | 0 | n/a | n/a | n/a |

Pair accuracy 0.96. Surfacing (shown by default vs worth surfacing): precision 1.00, recall 0.81, F1 0.89.

Confusion (gold rows, predicted columns): {"change": {"change": 17, "same": 4}, "same": {"same": 70}}

One-sided: {"flagged": 5, "flagged_truly_absent": 2, "flagged_truly_absent_not_routine": 0, "flagged_counterpart_changed": 3, "flagged_counterpart_present": 0, "shown_as_changed": 1, "shown_as_changed_truly_changed": 1, "cleared": 15, "cleared_truly_present": 10, "cleared_but_absent": 3, "cleared_but_changed": 2, "gold_absent": 5, "gold_absent_routine": 3, "gold_changed": 6, "gold_present": 10, "absent_precision": 0.4, "absent_recall": 0.4, "present_precision": 0.6666666666666666, "changed_recall": 0.6666666666666666}

Shown to the analyst: {"items": 23, "worth_review": 21, "precision": 0.9130434782608695}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.9560439560439561, "nli_assisted_accuracy": 0.9560439560439561, "nli_scored_pairs": 3}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 20 | 0.85 | 0.81 | 0.83 |
| 2.5% | 17 | 1.00 | 0.81 | 0.89 |
| 5% | 17 | 1.00 | 0.81 | 0.89 |
| 10% | 15 | 1.00 | 0.71 | 0.83 |
| 20% | 8 | 1.00 | 0.38 | 0.55 |

Retrieval precision: {"capital_returns": {"statements": 36, "on_topic": 28, "precision": 0.7777777777777778}, "debt": {"statements": 116, "on_topic": 112, "precision": 0.9655172413793104}}
