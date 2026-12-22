# Evaluation

Results and their meaning: `docs/EVALUATION_REPORT.md`. This file says what is here and how to reproduce it.

## Two kinds of data, kept apart

| Folder | Kind | What it is |
|---|---|---|
| `real/<company>/` | REAL | Sentence pairs and one-sided statements the system produced from real 10-K filings fetched from SEC EDGAR, labelled blind. |
| `synthetic/` | SYNTHETIC | 40 sentence pairs written by the build agent to cover the seven case types of the evaluation framework. Every row carries `"dataset": "SYNTHETIC"`. Controlled inputs, not evidence of accuracy on real filings. |

## Blind labelling protocol (real data)

1. `export_pairs.py <company> <run ids>` writes `sheet.jsonl` and `sheet.md` (statements only: no category, outcome,
   score, reason or ordering from the system) and, separately, `predictions.jsonl`.
2. The annotator labels from `sheet.md` and the filings only (`find.py <filing id> <words>` searches a filing), following
   `LABEL_GUIDE.md`, written before any item was labelled.
3. `labels.jsonl` is committed before `predictions.jsonl` is opened. The commit history shows the order.
4. `score_pairs.py <company>` is the only place the two files meet.

One annotator (the build agent) labelled every item. There was no second annotator and no agreement check.

A company whose errors were used to change the engine becomes a development set. The next check uses a company the
engine has not seen, with the engine frozen before that company was fetched. Later engine versions are scored again on
the same labels with `--variant <name>` and reported as development numbers, never as held-out numbers.

## Scripts

| Script | Measures |
|---|---|
| `export_pairs.py` | Writes the blind sheet and the predictions for the given runs (`--variant` for a rescore). |
| `find.py` | Searches a filing's text for sentences containing all the given words (labelling aid). |
| `score_pairs.py` | Alignment precision, pair accuracy, per-class precision, recall and F1, confusion matrix, surfacing precision and recall, one-sided (omission and new disclosure) precision and recall, what the analyst is shown by default, the NLI ablation, the change-threshold sweep, retrieval precision. |
| `distinct_items.py` | Item counts against distinct-text counts (a 10-K repeats sentences in Item 7 and Item 8). |
| `measure_pipeline.py` | Numeric fidelity (provenance and agreement with the filer's inline XBRL tags), evidence coverage (re-reads every quote at its offsets), retrieval recall against a keyword reference set. |
| `run_synthetic.py` | Runs the SYNTHETIC set through the pair decision, rules only and NLI-assisted. |
| `baselines.py` | Majority, text diff, figure diff and embedding-threshold baselines for pairs, and an exact-match baseline for one-sided items, on the same labelled items as the engine (held-out and c8). |
| `retrieval_pool.py` | `export`: pools the top 20 of keyword-only, meaning-only and hybrid retrieval into a blind relevance sheet (`real/retrieval/`). `score`: P@5, P@10, P@20, pooled recall@20 and nDCG@20 from the committed labels. |
| `llm_configs.py` | Real calls: two LLM configurations explain the same findings; kept, rejected and failed answers, latency, tokens. Uses provider quota. |
| `profile_dataset.py` | Filings, sizes, statements, lengths, repeated sentences, missing values, label coverage, processing and run times, recorded AI usage. |
| `list_errors.py` | Every wrong item with its gold label, the engine's route and the annotator's note (`results/errors.md`), from committed files only. |

Run every script from the repository root with the backend environment, for example
`backend\.venv\Scripts\python evaluation\score_pairs.py starbucks`. They read the database the API uses and never
write to it. Results land in `results/`.

## Reproducing the real sets

The real sets need the filings and the investigation runs in the database: ingest each company's 10-K filings for the
fiscal years in the report, create the investigation with the same topic and years, run it, then export with the run
ids. Statement offsets are tied to the filing's accession number and character span, so a fresh database produces the
same item ids when the extractor version is the same.
