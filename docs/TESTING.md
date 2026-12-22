# Testing

How to run every layer of tests, what each layer proves, and where each spec section 15 requirement is tested.
Real results with dates are in `docs/PHASE_STATUS.md` (test results log).

## Layers and commands

All backend commands run from `backend/` with the Python 3.12 virtual environment (`py -3.12 -m venv .venv`, then
`.venv\Scripts\python -m pip install -r requirements.lock` for the exact tested versions, or `requirements.txt` for
the ranges).

| Layer | Command | Network | What it proves |
|---|---|---|---|
| Unit | `.venv\Scripts\python -m pytest` | Blocked (conftest refuses non-loopback sockets; AI keys blanked) | Parsing, extraction, alignment, numeric rules, classification, review state machine, API contract, concurrency with real threads. Fake transports appear only here and are labelled in each test. |
| Live SEC | `.venv\Scripts\python -m pytest -m live` | Real SEC EDGAR (throttled, `SEC_USER_AGENT`) | Ingestion, processing, extraction, indexing, retrieval, comparison and the API workflow on real 10-K filings. |
| Live AI | `.venv\Scripts\python -m pytest -m ai_live` | Real AI provider (keys from the git-ignored `.env`, free-tier quota) | Real explanations pass schema and quote validation; real auth and billing errors are classified. A provider outage is a skip, never a pass. |
| PostgreSQL | see below | Loopback only | The same unit and live suites against PostgreSQL instead of SQLite. |
| Browser | `node design/prototype/app-*.mjs <outdir> ...` | The local API and Vite dev server | The real journey through the UI against the real API (no mock data). |

The default `pytest` run excludes `live`, `ai_live` and `models`. Combine markers as needed, for example
`pytest -m "live and not ai_live"`.

### PostgreSQL

SQLite (WAL, FTS5) is the default. The same schema runs on PostgreSQL:

```
pip install -r requirements-postgres.txt
set TEST_DATABASE_URL=postgresql+psycopg://user@127.0.0.1:5432/auditor_test
.venv\Scripts\python -m pytest            # each test drops and recreates the public schema of that database
.venv\Scripts\python -m pytest -m live
set DATABASE_URL=postgresql+psycopg://user@127.0.0.1:5432/auditor
.venv\Scripts\python -m alembic upgrade head
```

Use a database that holds nothing else: the unit-test fixture drops its `public` schema. What differs per database
(`app/schema_extras.py`): the keyword index is FTS5 on SQLite and a GIN index over `to_tsvector('english', ...)` on
PostgreSQL (queried with `to_tsquery` and ranked with `ts_rank_cd`); the append-only review history is a pair of
triggers on both; review posts and the engine's persist step serialise on the investigation row (on SQLite any write
also takes the database lock). Claim vectors are stored as blobs on both and searched exactly in numpy; pgvector is not
used.

### Browser scripts

Prerequisites: the API on 127.0.0.1:8020 (`cd backend; .venv\Scripts\python -m app`), the Vite dev server on
127.0.0.1:5180 (`cd frontend; npm run dev`), Microsoft Edge at its default path, and `playwright-core` installed in
`design/prototype`. On Git Bash prefix the commands with `MSYS_NO_PATHCONV=1`.

Other ports: set `API_PORT` in `.env` (and `CORS_ORIGINS` to the web address), start Vite with `WEB_PORT` and
`API_PORT` set, and run the scripts with `APP_URL=http://127.0.0.1:<web port>` and `API_URL=http://127.0.0.1:<api port>`.
The fresh-clone check in `docs/FINAL_TECHNICAL_AUDIT.md` ran this way on 5190 and 8030.

| Script | Arguments | Checks |
|---|---|---|
| `app-e2e.mjs` | `<outdir> <cik>` | The spec section 15 journey on a real company: library, ingestion until processed, investigation, run, findings list against the API, a decision by keyboard, re-run with the decision carried over, undo, settings save, discard and reset. Creates an investigation; archive it afterwards. |
| `app-flows.mjs` | `<outdir>` | Review queue keys (J, K, L, toast Undo), evidence page (M, note, Confirm, bar Undo, `]`), chronology marks, category filter, statement inspector, tables tab. Leaves every decision undone. |
| `app-search.mjs` | `<outdir>` | Ctrl K search, options agree with the API, Enter opens the company. |
| `app-a11y.mjs` | `<outdir>` | On 14 screens: one h1, landmarks, no positive tabindex, no duplicate ids, every control named, a 45-stop keyboard walk with visible focus, search dialog focus return, contrast of text tokens. |
| `app-progress.mjs` | `<outdir> <inv_id>` | The progress view appears while a run is active and the page moves to the new run. |
| `app-ai.mjs` | `<outdir> <finding_id>` | A real AI explanation through the UI (uses provider quota). |
| `app-shots.mjs` | `<outdir> <width> <path>=<name> ...` | Screenshots for visual review; fails on console errors or failed requests. |
| `app-demo.mjs` | `<outdir> [normal_inv=8] [difficult_inv=10] [foreign_cik]` | The three moments of `docs/DEMO.md`: normal use with verified evidence, an abstention with its reason, and a 20-F filer refused with a clear message. |

Each script prints PASS or FAIL per check and exits non-zero on any failure, page error or failed request.

## Spec section 15: unit and integration requirements

| Requirement | Unit tests | Live tests |
|---|---|---|
| SEC metadata extraction | `test_sec_client.py`, `test_discovery_and_facts.py` | `test_sec_live.py` |
| HTML parsing, section detection, table extraction | `test_processing.py` | `test_processing_live.py` |
| XBRL normalisation | `test_discovery_and_facts.py`, `test_processing.py` | `test_sec_live.py`, `test_processing_live.py` |
| Numerical comparison | `test_engine.py`, `test_edge_cases.py` | `test_engine_live.py` |
| Claim extraction | `test_claims.py` | `test_claims_live.py` |
| Claim alignment, semantic similarity | `test_retrieval_alignment.py`, `test_naming_and_regressions.py` | `test_retrieval_live.py` |
| Contradiction classification | `test_engine.py` (one test per category) | `test_engine_live.py` |
| Evidence traceability | `test_engine.py`, `test_edge_cases.py` | `test_engine_live.py`, `test_api_live.py` |
| Review-state transitions | `test_api.py`, `test_identity_and_idempotency.py`, `test_concurrency.py` | `test_api_live.py` |
| Database persistence, vector indexing, retrieval, comparison, API integration | `test_api.py`, `test_retrieval_alignment.py` | `test_api_live.py` (the whole workflow through the API on real Apple 10-Ks) |

## Spec section 15: end-to-end journey

| Step | Where |
|---|---|
| 1. Search for a company | `app-search.mjs` (Ctrl K, options against the API, Enter opens it); `app-e2e.mjs` adds it to the library through the UI |
| 2. Retrieve real filing metadata | `app-e2e.mjs` (company refresh job, real SEC); `test_api_live.py` |
| 3. Ingest filings, 4. Process documents, 5. Extract claims | `app-e2e.mjs` ("year chips reached Processed without a reload"); `test_api_live.py` |
| 6. Match related disclosures, 7. Generate candidates | `app-e2e.mjs` ("run N succeeded with M findings", findings list equals the API count) |
| 8. Inspect evidence | `app-flows.mjs` (evidence page, chronology, statement inspector, tables) |
| 9. Review a finding, 10. Verify persisted changes | `app-e2e.mjs` (decision by keyboard read back from the API, carried over to a re-run, undone); `app-flows.mjs` (note saved in the history) |

## Spec section 15: critical edge cases

| Edge case | Test (file::name) | What is asserted |
|---|---|---|
| Duplicate filings | `test_discovery_and_facts.py::test_upsert_filings_is_idempotent_and_preserves_provenance`, `test_sec_client.py::test_cache_prevents_duplicate_download` | A re-discovered filing is updated in place with its provenance; a document is downloaded once. |
| Missing sections | `test_processing.py::test_sections_and_notes` | Items 1 and 7A absent from the document are reported as missing, the others found. |
| Incorrect reporting periods | `test_discovery_and_facts.py::test_fiscal_year_map_uses_filing_focus_not_fact_period`, `test_engine.py::test_fiscal_year_resolves_to_company_calendar`, `test_engine.py::test_pairing_respects_basis_and_period`, live `test_sec_live.py::test_january_year_end_filer_fiscal_year` | Fiscal year comes from the filing's focus, not a fact's period; figures for different dates or bases are not paired; a January year end is labelled correctly. |
| Different currencies | `test_edge_cases.py::test_different_currencies_are_never_compared` | Dollars pair with dollars; the same figures in euros never pair with dollars. |
| Different units | `test_edge_cases.py::test_different_units_never_compare_and_scales_normalise` | A percentage never pairs with an amount; $5.0 billion and $5,000 million are the same value within tolerance. |
| Negative financial values | `test_engine.py::test_sign_flip_is_kept_with_reason`, `test_processing.py::test_numbers_cells_and_tolerance` | Parenthesised negatives parse as negative; a sign flip is kept with its reason. |
| Restated figures | `test_engine.py::test_respectively_gives_restatement_check_and_change`, `test_engine.py::test_category_numerical_inconsistency_same_period` | The same period stated with two values is a numerical inconsistency for review; "respectively" pairs prior and current values. |
| Changed accounting methods | `test_edge_cases.py::test_changed_accounting_method_is_reported_as_context` | An adopted ASU near the subject is reported as context; one about another subject is noted as elsewhere. |
| Similar wording, different meanings | `test_naming_and_regressions.py::test_negated_hedged_or_reversed_wording_is_not_the_same_statement`, `test_naming_and_regressions.py::test_a_negated_statement_is_never_found_in_a_table_row`, `test_engine.py::test_conditional_or_expectation_is_never_a_contradiction`, `test_naming_and_regressions.py::test_a_shared_topic_is_not_a_counterpart` | Negation, modal and direction changes are never "the same statement"; a conditional never makes a contradiction; sharing a topic is not a counterpart. |
| Different wording, similar meanings | `test_retrieval_alignment.py::test_alignment_pairs_identical_and_reworded_one_to_one`, `test_naming_and_regressions.py::test_a_statement_reworded_into_a_table_footnote_is_found_in_the_text` | Reworded statements align one to one; a statement moved into a table footnote is found, not reported as omitted. |
| Debt repayment | `test_engine.py::test_r_eng_04_debt_100_to_70_is_possible_repayment`, `test_engine.py::test_category_material_change_for_debt_decrease` | Debt 100 to 70 is a material change with "Possible repayment", never a contradiction. |
| Legitimate risk reduction | `test_edge_cases.py::test_legitimate_risk_reduction_is_a_change_for_review_not_a_contradiction` | Softer risk wording is not a potential contradiction; the intensity change is surfaced for the analyst. |
| Missing evidence | `test_edge_cases.py::test_evidence_that_does_not_re_slice_from_the_filing_is_dropped` | A quote that no longer re-slices from the stored document is unverified and its candidate is dropped. |
| Invalid LLM responses | `test_llm.py::test_invalid_outputs_rejected`, `test_ai_providers.py::test_gemini_finish_reasons_fail_closed` | Malformed, unquoted or fraud-asserting outputs are rejected and stored as failed, never shown. |
| External API failures | `test_sec_client.py::test_job_requeued_after_upstream_5xx`, `test_sec_client.py::test_404_is_not_retried`, `test_api.py::test_upstream_and_model_errors_map_to_502_404_503` | SEC 5xx is retried, 404 fails at once; upstream and model errors map to 502, 404 and 503 with one error shape. |
| Database interruptions | `test_edge_cases.py::test_database_interruption_mid_job_rolls_back_and_retries`, `test_discovery_and_facts.py::test_interrupted_jobs_are_requeued` | An OperationalError mid-job rolls back its half-written rows and the job retries to success; jobs left running by a crash are requeued. |
| Retry behaviour | `test_discovery_and_facts.py::test_failed_job_retries_with_backoff_then_fails`, `test_sec_client.py::test_retries_429_then_succeeds_and_honours_retry_after`, `test_ai_providers.py::test_retry_honours_retry_after_and_then_succeeds`, `test_ai_providers.py::test_deadline_bounds_retries_and_chain` | Backoff then permanent failure with the error kept; Retry-After honoured; retries bounded by a deadline. |
| Duplicate jobs | `test_discovery_and_facts.py::test_enqueue_deduplicates_active_jobs`, `test_llm.py::test_asking_twice_for_the_same_finding_makes_one_call` | An active job with the same key is not enqueued twice; a repeated explain request makes one provider call. |

## Results

Latest full rerun, 2026-12-22, after the Phase 14 audit fixes (the dated history is in `docs/PHASE_STATUS.md`).

| Layer | Result |
|---|---|
| Unit, SQLite | 211 passed, 23 deselected, 19.27 s |
| Unit, PostgreSQL 17 | 211 passed, 23 deselected, 45.15 s |
| Live SEC, SQLite | `-m "live and not ai_live"`: 13 passed, 115.22 s (the fourteenth live test also carries `ai_live` and runs with the next row) |
| Live AI | `-m ai_live`, prompt p3: 9 passed, 1 skipped, 117.92 s |
| SYNTHETIC set (`evaluation/run_synthetic.py`) | 40 cases: rules only 0.55, NLI assisted 0.675 (unchanged by the fixes) |
| Browser scripts | On the fresh clone: app-e2e 15 of 15, app-search 4 of 4, app-flows 13 of 13, app-a11y 25 of 25. On the development instance with the c10 engine: app-demo 10 of 10, app-shots without console errors. Last run in Phase 13 on c8: app-progress 2 of 2, app-ai 3 of 3 (the p3 prompt is covered by the live AI row) |
| Fresh clone | Set up with the README's steps on ports 8030 and 5190 with an empty database and model cache; see `docs/FINAL_TECHNICAL_AUDIT.md` |

The audit regressions are in `tests/unit/test_audit_findings.py`; each one runs a trigger from the independent review
and failed on the code before its fix.
