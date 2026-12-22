---
name: rescore-evaluation
description: Rescore the disclosure auditor's evaluation after an engine change (EXTRACTOR_VERSION bump, classifier or alignment change) without touching the blind labels, and report the result as a development number. Use whenever engine behaviour changes and the evaluation report must stay true.
---

# Rescore the evaluation

The blind labels in `evaluation/real/<company>/labels.jsonl` are fixed. They were committed before the predictions
were opened, and the git history shows that order. Never edit a label because the engine now disagrees with it. A
label is changed only for a documented annotation error, in its own commit, with the reason in the commit message.

## Steps

1. If `EXTRACTOR_VERSION` changed (`backend/app/claims/extractor.py`), the job worker requeues filings whose claims are
   stale when it starts (`requeue_stale` in `app/jobs/upgrade.py`, called from `app/jobs/worker.py`). Wait until every filing of the evaluated investigations is processed again.
2. Re-run the evaluated investigations (Costco 7 and 8, Target 9, Starbucks 10 in the development database), through
   the UI or with `POST /api/investigations/<id>/runs`.
3. From the repository root, with the backend venv:
   ```
   backend\.venv\Scripts\python evaluation\export_pairs.py <company> <run ids> --variant <name>
   backend\.venv\Scripts\python evaluation\score_pairs.py <company> --variant <name>
   backend\.venv\Scripts\python evaluation\baselines.py
   backend\.venv\Scripts\python evaluation\measure_pipeline.py <company> <run ids>
   backend\.venv\Scripts\python evaluation\list_errors.py
   ```
   Check each script's arguments before running it (the usage line at the top of the file; the scripts read
   `sys.argv` and have no `--help`). The README in
   `evaluation/` lists what each one measures.
4. Report the new figures in `docs/EVALUATION_REPORT.md` section 3 (development results) as development numbers, next
   to the held-out ones, never in place of them. A company used to fix a defect is a development set from then on.
5. Unit tests must still pass (`cd backend; .venv\Scripts\python -m pytest -q`).

## Never

- Score a variant against labels that were written after its predictions were seen.
- Quote a development number as held-out.
- Tune a threshold on the held-out labels and then report it on them.
