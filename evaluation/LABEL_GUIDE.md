# Label guide

Written before any item was labelled. The annotator sees a sheet with the statements only: no category, outcome, score,
reason or ordering from the system. Predictions are kept in a separate file and joined only by the scoring script.

## Pair items (an earlier statement A and a later statement B)

Choose one `label`:

| Label | Use when | Spec section 16 case |
|---|---|---|
| `misaligned` | A and B are not about the same matter (different instrument, measure, program or event), so they should not have been paired at all, even if their wording overlaps. | Similar wording, different meanings |
| `same` | Same meaning. Differences are wording, order, formatting, or a routine roll-forward (a date or year updated) that a reviewer would not need to see. | Different wording, same meaning |
| `change` | Same matter, and the disclosed fact, amount, status, plan or risk changed in a way an analyst would want to see. Both statements can be true at their own dates. Includes a figure that moved and is explained in the filing. | Legitimate business change; explained numerical difference |
| `contradiction` | Same matter and a comparable period and scope, and A and B cannot both be true. | Genuine apparent contradiction |
| `numerical_inconsistency` | The same figure for the same period and basis is stated with two different values beyond rounding, without a stated restatement. | Genuine apparent contradiction (numeric form) |
| `not_comparable` | Same matter, but the statements or figures cannot be compared as stated (different basis, period, scope or unit). | Non-comparable claims |
| `insufficient` | The two statements and their filings do not allow a decision. | Insufficient evidence |

Optional `explained: true` on a `change` when the filing itself states the reason for the difference (a repayment,
issuance, program authorisation, restatement or rounding).

## One-sided items (a statement in one filing, the other filing named)

Search the other filing (`evaluation/find.py`) with words of your own choosing. Choose one `label`:

| Label | Use when |
|---|---|
| `absent` | No statement in the other filing says the same thing, in words or in a table. The appearance or disappearance is real. |
| `present` | The other filing says the same thing somewhere (any section, a table, a footnote). Record where in `note`. |
| `insufficient` | Cannot tell (for example, the statement is too vague to search for). |

## Topic relevance (every statement shown)

`a_on_topic` / `b_on_topic` (pairs) or `on_topic` (one-sided): true when the statement is about the investigation's
topic as a reader of a 10-K would understand it (debt and borrowings: notes, commercial paper, credit facilities,
leases only where described as financing, interest on debt; share repurchases and dividends: buyback programs,
repurchases made, dividends declared or paid, special dividends).

## Rules for the annotator

- Decide from the statements and the filings, not from what the system would do.
- When torn between `same` and `change`, ask: would an analyst reviewing year-over-year disclosure want this surfaced?
- Never use `contradiction` for statements that differ only because time passed.
- Record anything unusual in `note`.

## Amendment 1 (2026-12-22, after reading the Costco sheet and before any prediction was opened)

Two one-sided situations did not fit the labels above, so two were added:

| Label or flag | Use when |
|---|---|
| `changed` (label) | The other filing has a statement about the same matter but with different content (for example "immaterial at the end of 2025" against "no short-term borrowings at the end of 2026"). The item should have been a pair showing a change, not an appearance or a disappearance. For scoring it counts as "should be surfaced". |
| `routine: true` (flag on `absent`) | The appearance or disappearance is real but follows from time passing: a year-over-year explanation that rolls off, a description of a past event no longer repeated. Correct, but of little interest to an analyst. |
