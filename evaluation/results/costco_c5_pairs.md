# Results: costco (c5)

Export commit 05538c8; runs 32 (capital_returns), 33 (debt).

Items scored 115: 93 pairs, 22 one-sided. Labelled items 115; labelled but not produced by these runs 0; produced but never labelled 0.

Alignment precision 1.00 (0 of 93 pairs misaligned).

| Class | Gold | Predicted | Precision | Recall | F1 |
|---|---|---|---|---|---|
| same | 71 | 76 | 0.93 | 1.00 | 0.97 |
| change | 22 | 17 | 1.00 | 0.77 | 0.87 |
| contradiction | 0 | 0 | n/a | n/a | n/a |
| numerical_inconsistency | 0 | 0 | n/a | n/a | n/a |
| not_comparable | 0 | 0 | n/a | n/a | n/a |
| insufficient | 0 | 0 | n/a | n/a | n/a |

Pair accuracy 0.95. Surfacing (shown by default vs worth surfacing): precision 1.00, recall 0.77, F1 0.87.

Confusion (gold rows, predicted columns): {"change": {"change": 17, "same": 5}, "same": {"same": 71}}

One-sided: {"flagged": 4, "flagged_truly_absent": 1, "flagged_truly_absent_not_routine": 0, "flagged_counterpart_changed": 3, "flagged_counterpart_present": 0, "shown_as_changed": 1, "shown_as_changed_truly_changed": 1, "cleared": 17, "cleared_truly_present": 11, "cleared_but_absent": 4, "cleared_but_changed": 2, "gold_absent": 5, "gold_absent_routine": 3, "gold_changed": 6, "gold_present": 11, "absent_precision": 0.25, "absent_recall": 0.2, "present_precision": 0.6470588235294118, "changed_recall": 0.6666666666666666}

Shown to the analyst: {"items": 22, "worth_review": 21, "precision": 0.9545454545454546}

NLI ablation: {"decisions_that_differ": 0, "rules_only_accuracy": 0.946236559139785, "nli_assisted_accuracy": 0.946236559139785, "nli_scored_pairs": 3}

| Change threshold | Surfaced | Precision | Recall | F1 |
|---|---|---|---|---|
| 1% | 20 | 0.85 | 0.77 | 0.81 |
| 2.5% | 17 | 1.00 | 0.77 | 0.87 |
| 5% | 17 | 1.00 | 0.77 | 0.87 |
| 10% | 15 | 1.00 | 0.68 | 0.81 |
| 20% | 8 | 1.00 | 0.36 | 0.53 |

Retrieval precision: {"capital_returns": {"statements": 36, "on_topic": 28, "precision": 0.7777777777777778}, "debt": {"statements": 120, "on_topic": 112, "precision": 0.9333333333333333}}
