# Evaluation report

Phase 13 deliverable. Every number here comes from a committed file under `evaluation/results/`, produced by a script in
`evaluation/` (see `evaluation/README.md` for the reproduction commands). Nothing in this report is estimated.

## 1. What is evaluated, and how

The task is a classification of statement pairs taken from two annual reports (10-K) of one company:

| Gold label (LABEL_GUIDE.md) | Meaning | Engine outputs counted as this label |
|---|---|---|
| `same` | The later statement says the same thing (reworded or updated with no material change) | stable comparison, `not_comparable` counts as wrong |
| `change` | A real change worth an analyst's attention (figure, terms, new event) | `material_change` |
| `contradiction` | The two statements cannot both be true for the same period | `potential_contradiction` |
| `numerical_inconsistency` | Two values for one figure and one period | `numerical_inconsistency` |
| `insufficient` | Not decidable from the two statements | `insufficient_evidence` |
| `misaligned` | The engine paired two statements about different things | excluded from accuracy, reported as alignment precision |

One-sided items (a statement found in one filing only) are labelled `absent` (truly missing from the other filing),
`present` (the content is elsewhere in the other filing) or `changed` (present, with different facts).

"Worth surfacing" means gold `change`, `contradiction`, `numerical_inconsistency` or `insufficient`; "surfaced" means the
product shows the item by default. Surfacing precision and recall are the numbers an analyst feels.

### Protocol

1. Run the engine on real SEC filings (no tuning on the company).
2. Export a blind sheet: statements only, shuffled with a fixed seed, no prediction, no category (`export_pairs.py`).
3. Label every item from the filing text (`LABEL_GUIDE.md`), and commit the labels before predictions are opened.
4. Score with `score_pairs.py`. The commit that holds the labels predates the commit that holds the results.
5. Errors found on a set may be fixed afterwards, and that set then becomes a development set. Its held-out number stays
   the one measured at the engine frozen for it. A fresh company becomes the next held-out set.

| Set | Filings (10-K, fiscal years) | Labels committed | Engine frozen at | Result committed |
|---|---|---|---|---|
| Costco (CIK 0000909832) | FY2024, FY2025, FY2026 | e0feafd | fc7b6a4 | e7f4860 |
| Target (CIK 0000027419) | FY2023, FY2024, FY2025 | 4fefb50 | ef995b1 | 05538c8 |
| Starbucks (CIK 0000829224) | FY2024, FY2025, FY2026 | 910dbb1 | a62da17 (export 05538c8; `git diff a62da17 05538c8 -- backend/ frontend/` is empty) | 080ccdf |

The three companies share no filings, so no document or entity overlaps between sets. The models are pretrained and
were never trained on these labels (see `docs/MODEL_CARD.md`).

### Disclosures about the protocol

- **One annotator**: the build agent labelled all items. There is no inter-annotator agreement figure.
- **The success criteria came first, the baselines later.** The success criteria (PRODUCT_DISCOVERY.md, section 12)
  were written in Phase 1, before any engine existed. The baselines (section 4) were written after the engine was
  built and evaluated, so they could not influence the engine.
- **A scorer change after the labels were seen (Costco).** The first scoring of the Costco held-out set gave pair
  accuracy 0.86 and change recall 0.59. Reading the output showed that comparisons the product shows inside another
  finding (attached as context to an XBRL finding, or merged into a duplicate finding with the same fingerprint) had
  been counted as `same`. The exporter was changed to count them by their recorded category before the result was
  committed (e7f4860), giving 0.88 and 0.68. The change is to how the scorer reads the product's output; the engine
  was not touched, but the change was made after the labels were seen.
- **Development sets.** All three sets became development sets after their held-out scoring (fixes c4, c5, c6, and
  c7 and c8 from the SYNTHETIC set). The c8 numbers below are therefore not independent evidence.
- **Retrieval, LLM and pipeline measurements** (sections 5 to 7) ran on the c8 runs of these same filings, which the
  extractor was developed on. The retrieval relevance labels are new (written blind for this comparison); the
  retrieval code was not changed after they were written.
- **SYNTHETIC set**: written by the build agent, committed before it was first run (4a49859), then used to fix the
  extractor (c7, c8). Its later numbers are development numbers.

## 2. Held-out results (the numbers to quote)

| Set | Pairs (distinct texts) | Pair accuracy | Distinct accuracy | Alignment precision | Change P / R | Surfacing P / R / F1 | Shown to analyst: worth review |
|---|---|---|---|---|---|---|---|
| Costco | 93 (69) | 0.88 | 0.84 | 1.00 | 0.94 / 0.68 | 0.94 / 0.68 / 0.79 | 18 of 20 (0.90) |
| Target | 54 (38) | 0.89 | 0.84 | 1.00 | n/a (0 predicted) / 0.00 | 1.00 / 0.33 / 0.50 | 4 of 7 (0.57) |
| Starbucks | 58 (34) | 0.86 | 0.88 | 1.00 | 0.00 / 0.00 | 0.25 / 1.00 / 0.40 | 21 of 29 (0.72) |

0 of 205 labelled pairs were misaligned. Distinct accuracy counts each distinct pair of texts once (Item 7 and Item 8
often repeat a sentence; `distinct_items.py`).

One-sided items (held-out):

| Set | Items | Gold absent / present / changed | Flagged absent | Absent precision | Absent recall |
|---|---|---|---|---|---|
| Costco | 22 | 5 / 11 / 6 | 4 | 0.25 | 0.20 |
| Target | 14 | 5 / 3 / 6 | 5 | 0.40 | 0.40 |
| Starbucks | 44 | 19 / 18 / 7 | 20 | 0.80 | 0.84 |

On Starbucks the two gold changes were surfaced as `insufficient`, so the change class scores 0 while surfacing
recall is 1.00. The four false changes were one currency translation (a yen credit facility, unchanged in yen, whose
dollar translation moved about 6% with the exchange rate), counted in Item 7 and Item 8 for two facilities.

Change threshold sweep (the relative change above which a figure difference is surfaced; default 5%):

| Threshold | Costco P / R | Target P / R | Starbucks P / R |
|---|---|---|---|
| 1% | 0.79 / 0.68 | 1.00 / 0.33 | 0.17 / 1.00 |
| 2.5% | 0.94 / 0.68 | 1.00 / 0.33 | 0.17 / 1.00 |
| 5% (default) | 0.94 / 0.68 | 1.00 / 0.33 | 0.25 / 1.00 |
| 10% | 0.93 / 0.59 | 1.00 / 0.33 | 0.50 / 1.00 |
| 20% | 0.88 / 0.32 | 1.00 / 0.33 | 0.50 / 1.00 |

The Starbucks false positives depend on the exchange-rate move (about 3% FY2024 to FY2025, about 6% FY2025 to FY2026),
which is why raising the threshold helps there. They were fixed structurally in c6 (a translated figure is never compared
on its own), not by moving the threshold.

**NLI ablation:** on all three real sets, no decision differs between rules only and NLI assisted (`nli_scored_pairs`
3, 4 and 0). NLI has no measurable effect on the real data (section 8).

**Retrieval precision** (statements retrieved for the topic that are on topic, held-out runs): Costco capital returns
0.78 (28 of 36), Costco debt 0.93 (112 of 120), Target debt 0.90 (85 of 94), Starbucks debt 0.98 (118 of 120).

## 3. Development results (after fixes; not independent)

| Set | Engine | Pairs | Pair accuracy | Distinct accuracy | Surfacing P / R | Shown to analyst | Absent P / R |
|---|---|---|---|---|---|---|---|
| Costco | c8 | 103 (13 statements c7 newly extracted, labelled before their predictions were opened, 53337a5) | 0.96 | 0.95 | 1.00 / 0.83 | 0.92 | 0.40 / 0.40 |
| Target | c8 | 54 | 0.93 | 0.90 | 1.00 / 0.67 | 0.50 | 0.40 / 0.40 |
| Starbucks | c8 | 58 | 0.93 | 0.94 | 0.50 / 1.00 | 0.83 | 0.80 / 0.84 |

Fixes in order: c4 (Costco errors: "May" as a month, comparative periods, "at the end of <year>", per-share basis,
"X or Y" roles), c5 (Target errors: "by $X" counts as a change only after a change verb), c6 (Starbucks: currency
translation role), c7 (SYNTHETIC: lexicon additions), c8 (a regression from c7: short headings became claims; fixed and
tested). The Starbucks c6 rescore lowered one-sided changed recall from 0.71 to 0.57: item 9d714ca4e7 had been "changed"
at a62da17 only because the filing-wide counterpart was the wrong facility.

Phase 14 rescore (c10, prompt p3; runs 52 to 55): after the fixes from the independent audit
(`docs/FINAL_TECHNICAL_AUDIT.md`), 0 of 295 labelled items changed prediction against c8 (Costco 125, Target 68,
Starbucks 102), and every re-run produced the same findings as the run before it. The c8 rows above therefore also
describe c10. The fixes close failure modes these filings do not contain; they are covered by regression tests.

## 4. Baselines on the same items (controlled comparison)

`evaluation/baselines.py`, results in `evaluation/results/baselines.md`. Every system sees the same labelled items and is
scored by the same rules. The baselines decide only the pair step: the pairs themselves are the engine's aligned pairs
(alignment precision 1.00), so this compares decision methods, not retrieval.

- B0 majority: everything is `same`.
- B1 text diff: `change` whenever the normalised wording differs (what a document diff shows).
- B2 figure diff: `change` whenever the currency and percent figures in the two statements differ (same parser as the
  engine, `find_amounts`).
- B3 embedding: `change` when the MiniLM cosine is below 0.95, a value fixed before scoring.
- B4 exact match (one-sided): `absent` unless the same normalised sentence occurs anywhere in the other filing.

| Set | System | Pair accuracy | Surfaced | Surfacing P | Surfacing R | F1 |
|---|---|---|---|---|---|---|
| Costco | B0 majority | 0.76 | 0 | n/a | 0.00 | n/a |
| Costco | B1 text diff | 0.78 | 42 | 0.52 | 1.00 | 0.69 |
| Costco | B2 figure diff | **0.92** | 27 | 0.78 | 0.95 | **0.86** |
| Costco | B3 embedding | 0.73 | 17 | 0.41 | 0.32 | 0.36 |
| Costco | Engine, held-out | 0.88 | 16 | **0.94** | 0.68 | 0.79 |
| Target | B0 majority | 0.89 | 0 | n/a | 0.00 | n/a |
| Target | B1 text diff | 0.74 | 20 | 0.30 | 1.00 | 0.46 |
| Target | B2 figure diff | **0.94** | 5 | 0.80 | 0.67 | **0.73** |
| Target | B3 embedding | 0.87 | 7 | 0.43 | 0.50 | 0.46 |
| Target | Engine, held-out | 0.89 | 2 | **1.00** | 0.33 | 0.50 |
| Starbucks | B0 majority | 0.97 | 0 | n/a | 0.00 | n/a |
| Starbucks | B1 text diff | 0.50 | 31 | 0.06 | 1.00 | 0.12 |
| Starbucks | B2 figure diff | 0.83 | 12 | 0.17 | 1.00 | 0.29 |
| Starbucks | B3 embedding | 0.83 | 12 | 0.17 | 1.00 | 0.29 |
| Starbucks | Engine, held-out | 0.86 | 8 | **0.25** | 1.00 | **0.40** |

One-sided:

| Set | System | Flagged absent | Absent P | Absent R |
|---|---|---|---|---|
| Costco | B4 exact match | 15 | 0.33 | 1.00 |
| Costco | Engine, held-out | 4 | 0.25 | 0.20 |
| Target | B4 exact match | 14 | 0.36 | 1.00 |
| Target | Engine, held-out | 5 | 0.40 | 0.40 |
| Starbucks | B4 exact match | 35 | 0.54 | 1.00 |
| Starbucks | Engine, held-out | 20 | 0.80 | 0.84 |

What this says, without softening it:

- **The figure-diff baseline beats the held-out engine on two of three sets** in pair accuracy (Costco 0.92 vs 0.88,
  Target 0.94 vs 0.89) and in surfacing F1 (0.86 vs 0.79, 0.73 vs 0.50). The engine wins on Starbucks (F1 0.40 vs 0.29),
  where differing figures are mostly not changes (currency translations, multi-year lists).
- The engine's advantage is **precision**: 0.94 and 1.00 against 0.78 and 0.80 on Costco and Target, at the cost of
  recall (0.68 and 0.33 against 0.95 and 0.67). It surfaces fewer items, and those it surfaces are almost always worth
  review. It also abstains (`insufficient_evidence`, `not_comparable`) where the baseline guesses, and attaches period,
  unit and scope checks that the baseline does not have.
- The engine's c8 development numbers (Costco 0.96, Target 0.93, Starbucks 0.93) exceed the baseline, but they were
  reached by fixing errors on these sets, so they do not settle the comparison.
- B2 uses today's number parser, which was itself improved on these sets (c4 to c8). If anything, that favours the
  baseline.
- On one-sided items the exact-match baseline has perfect recall (anything reworded is flagged) and poor precision.
  On Costco held-out it beats the engine on both (0.33 vs 0.25 precision); on Starbucks the engine is much better
  (0.80 vs 0.54 precision, 0.84 vs 1.00 recall).
- No tuning was done after this comparison to close the gaps: that would turn the held-out sets into development sets.

**Decision:** the engine stays the product's decision method because an analyst-facing tool is judged on what it shows
(precision 0.94 to 1.00 on two sets, every item with verified evidence and stated reasons), and because the baseline has
no answer for translations, multi-year lists, scope or period mismatches. The recall gap is the main weakness and is
reported as such; the figure-diff signal is the obvious next feature to add to the engine as a recall aid.

## 5. Retrieval: keyword only and meaning only against hybrid

`evaluation/retrieval_pool.py`, results in `evaluation/results/retrieval.md`. For 4 (filing, topic) pools (Costco
FY2026 debt and capital returns, Target FY2025 debt, Starbucks FY2026 debt), each system returned its top 20 claims with
the product's section filter. The union (103 statements) was labelled on topic or not in a sheet with no system, rank or
score, and the labels were committed (a929d7e) before scoring (e30962c). 87 of 103 are on topic. Recall is pooled.

| System | P@5 | P@10 | P@20 | Pooled recall@20 | nDCG@20 |
|---|---|---|---|---|---|
| Hybrid (product: dense + BM25, reciprocal rank fusion) | 0.95 | 0.97 | **0.94** | **0.83** | **0.96** |
| Keyword only (BM25) | **1.00** | **1.00** | 0.87 | 0.79 | 0.93 |
| Meaning only (MiniLM dense) | 0.95 | 0.93 | 0.88 | 0.82 | 0.93 |

The hybrid is best on the full list (P@20, recall, nDCG), but the margin is small and keyword-only search is better at
the top of the list (P@5 and P@10) and on the Costco capital-returns pool (recall 1.00 vs 0.93). With four pools, the
differences are not statistically meaningful. **Decision:** keep the hybrid, because the engine consumes the whole top
list rather than the top 5 and the hybrid never did worse than the weaker of the two on any pool; the evidence for it
is modest and is reported as modest.

## 6. LLM configurations (optional explanation)

`evaluation/llm_configs.py`, results in `evaluation/results/llm_configs.md`. Real API calls, prompt version p2, 8
findings from the c8 runs (5 material changes, 3 numerical inconsistencies), same evidence package and the product's own
validation (JSON schema, every quote verbatim in its evidence block, no accusatory language).

| Provider | Models | Kept | Rejected by validation | Provider failures | Median latency | Max latency |
|---|---|---|---|---|---|---|
| Gemini | gemini-3.5-flash-lite (fallback gemini-flash-lite-latest) | 7 of 8 | 1 (asserted misconduct: "indication of wrongdoing") | 0 | 7.6 s | 11.8 s |
| Groq | openai/gpt-oss-20b | 8 of 8 | 0 | 0 | 0.7 s | 7.8 s |

Generation settings (from the adapters): JSON constrained by schema (Gemini `responseJsonSchema`, Groq `response_format`
strict json_schema), at most 2000 output tokens, reasoning level "low" (Gemini `thinkingLevel`, Groq `reasoning_effort`),
temperature left at the provider default, no seed (neither API offers a deterministic seed for these models).

Caveats: the advisory category agreed with the engine on every kept answer (7 of 7, 8 of 8), but the prompt includes the
engine's category, so this is not independent evidence of correctness. Eight findings from two categories is a small
sample. The rejected Gemini answer shows the output guard doing its job: the explanation was not shown. These 16 calls
bypass the application's usage log (they do not go through `explain_finding`), so the dataset profile's AI usage count
(2 calls) does not include them.

**Decision:** both are usable; the product keeps Gemini as primary with Groq as fallback (already the configured order),
and the measured latency argues for Groq as primary when the explanation is shown interactively. That is a setting
(`AI_PROVIDER`), not a code change.

## 7. Pipeline measurements (c8 runs)

`evaluation/measure_pipeline.py`, results in `evaluation/results/<set>_pipeline.md`.

| Measure | Costco | Target | Starbucks |
|---|---|---|---|
| Figures whose document text at the stored offsets equals the figure | 390 of 390 | 364 of 364 | 653 of 653 |
| Figures linked to an inline XBRL fact | 114 | 188 | 223 |
| Linked value agrees with XBRL, as stored | **29 (0.25)** | 188 (1.00) | 223 (1.00) |
| Agrees once the document's stated scale is applied | 1.00 | 1.00 | 1.00 |
| Findings with evidence for every side the category needs | 33 of 33 | 21 of 21 | 25 of 25 |
| Evidence quotes equal to the document text when re-read | 68 of 68 | all | all |

Costco writes its figures under an "in millions" heading ("$953"), and the extractor stores the figure as written (953);
the XBRL tag carries the scale (953,000,000). Comparisons are unaffected because both years use the same convention and
the change is a ratio: across the 82 relative changes in the four c8 runs, none is a scale mismatch (all below 50x). What
is affected is the absolute value shown in a claim, which reads as written in the filing. This is a known limit.

Two rules in this script were corrected after its first output was read, and both corrections are in the commit history:
percentages are compared with XBRL "pure" values divided by 100 (2.62% against 0.0262), and a one-sided finding (a
statement with no counterpart) needs only the side it was found in, as the engine designs it, not both.

Retrieval recall against a keyword reference set (regular expressions per topic over target-section prose of 40
characters or more; not human labels): Costco debt 0.91 to 0.92, Costco capital returns 0.65 to 0.68, Target debt
0.86 to 0.91, Starbucks debt 0.69 to 0.74. Most losses happen at extraction (a sentence not taken as a claim), not at
retrieval.

## 8. Error analysis

`evaluation/list_errors.py` writes `evaluation/results/errors.md` with every wrong item, its gold label, the engine's
route and the annotator's note. Held-out: Costco 21 wrong items, Target 16, Starbucks 17; c8: 12, 15, 14.

Recurring failure types (held-out, with examples):

1. **"Found elsewhere" clears a statement whose counterpart changed** (the most frequent type, on all three sets).
   The one-sided path searches the whole other filing; a reworded sentence about the same subject is found and the item
   is cleared, even when its figures or event differ. Costco 16fada9efd, 3cb4f12d1f, 6d798e190c; Target items on 2024
   issuances and interest expense; Starbucks the 2021 facility maturing in 2026. Gating the match on instrument identity
   was considered and not done.
2. **New events read as "found elsewhere"** (gold absent): Costco 87d7b3ca88 and c66d2db6fb (the August 2026 revolver
   renewal), Starbucks footnotes on notes that matured.
3. **Multi-year list against a single-year sentence gives not_comparable**: Costco 665a1518b6, 91f3c5a095, dec0f2a1e2
   (the change is visible to a reader, but the engine cannot pair one figure against a list of three periods).
4. **Percentage-only or wording-only changes read as same**: Costco a819ab8cb7 and b7e77e45d6 (dividend increase 14%
   then 12%, then 13%), Target forward-looking list adding tariffs, net floating position $450 million to $1.7 billion.
5. **Currency translations** (Starbucks, 4 pairs): fixed in c6.
6. **Facility replacement read as insufficient** (Starbucks): a facility replaced by a new one is a change the engine
   does not recognise as one event.

Weak inputs: sentences listing several years, sentences whose subject is named only by a defined term ("the 2025 credit
facility"), and short MD&A explanations of year-over-year differences that roll off the next year.

Sensitivity to data changes: the threshold sweep (section 2) and the extractor versions (section 3) show it. Moving the
change threshold from 5% to 10% changes Starbucks precision from 0.25 to 0.50 and Costco recall from 0.68 to 0.59. One
extractor change (c7) introduced a regression (headings as claims) that the rescores caught.

SYNTHETIC set (40 cases, controlled inputs, `evaluation/results/synthetic.md`): first run before any fix (f7487b7)
NLI-assisted 0.475, rules only 0.425; after c7 and c8 (development) NLI-assisted 0.68, rules only 0.55, 2 false alarms
of 21. It is the only place where NLI changes decisions (contradiction recall 0.83 with NLI, 0.00 without). Remaining
errors: gen-2 ("did not repurchase any shares" not extracted), leg-5 and dif-3 (not extracted), non-4 ("net of the
current portion" before the figure not read as a basis), sim-3 (different note years not a scope conflict), sim-4
(operating against free cash flow gives a false change), sim-5 and sim-6 (read as same), dif-4 ("total" against an
unspecified basis gives not comparable), and insufficient 0 of 4 (the engine assigns the filing's period by default).

## 9. What cannot be measured on real data

No contradiction and no numerical inconsistency occurred in the 205 labelled real pairs: real 10-K filings rarely
contradict themselves between consecutive years. Those two classes are measured only on the SYNTHETIC set and in unit
tests, and real-data precision for them is unknown.

## 10. Layers and their measured benefit

| Layer | Measured benefit | Decision |
|---|---|---|
| Hybrid retrieval over keyword only | Small: P@20 0.94 vs 0.87, recall 0.83 vs 0.79; worse at P@5 | Keep (whole list is consumed); reported as modest |
| Deterministic engine over figure diff | Higher precision (0.94 / 1.00 vs 0.78 / 0.80), lower recall; lower accuracy on 2 of 3 held-out sets | Keep, with the recall gap stated |
| NLI (DeBERTa) | None on real data (0 decisions differ on 3 sets); on SYNTHETIC 5 more of 40 cases right (0.55 to 0.68) | Keep as an option, on by default only because contradictions are absent from the real sets and present in SYNTHETIC; can be switched off per investigation (`use_nli`) with no measured loss on real data |
| LLM explanation | Not a decision layer; 15 of 16 answers passed validation | Optional, off unless a key is configured |
