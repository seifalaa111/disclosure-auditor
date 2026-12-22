# Requirements Traceability

Source: Master Execution Prompt V2 (MEP). Section numbers refer to it.
Status values: NOT STARTED, IN PROGRESS, DONE (implemented and verified), PARTIAL (implemented, verification incomplete), BLOCKED (external reason given), NOT IMPLEMENTED (reason given).
Reviewed at the end of every phase. Verification column names the test, script or screenshot that proves the result.

## Discovery, design, process (MEP 0-4, 14)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-PROC-01 | Repository audit doc | 0 | docs/REPOSITORY_AUDIT.md | DONE | Doc review | Greenfield + env findings recorded |
| R-PROC-02 | Phase status doc with exit criteria and test results | 0-15 | docs/PHASE_STATUS.md | IN PROGRESS | Updated each phase | |
| R-PROC-03 | CLAUDE.md, focused skills, subagents, hooks (MEP 0) | 0, 3, 14 | .claude/ | DONE | Files exist and are used | CLAUDE.md (project rules); skills `.claude/skills/verify-gates`, `rescore-evaluation` (the Phase 14 rescore followed it); read-only agents `code-auditor` (ran the Phase 14 independent review), `design-reviewer`, `test-validator`; PreToolUse hook `.claude/hooks/check_staged.py` blocks a commit that stages `.env` or key patterns (pipe-tested: clean 0, .env 2, key 2, placeholder 0) |
| R-PROC-04 | Token limits, token/cost tracking, cheap vs strong model (MEP 0.13-15) | 9-10 | llm/, model_usage table, Settings screen | DONE | Unit tests + API + UI | Token limits, per-run call cap, model_usage rows with token counts and cost estimates, strong/cheap tiers; GET /api/usage and /api/usage/summary; editable through PUT /api/settings (keys checked, secrets refused); Settings screen shows usage per model and task (screenshots `settings-*.png`, app-e2e saves, discards and resets an override). Exercised against real Gemini and Groq calls; see R-AI-07 |
| R-PROC-05 | Cache claims, embeddings, filing metadata (MEP 0.9) | 5-8 | raw cache, DB | DONE | Re-run shows cache hits | Raw SEC responses cached on disk with sha256 (test_cache_prevents_duplicate_download); filing upsert idempotent (test_upsert_filings_is_idempotent_and_preserves_provenance); processing, claims and embeddings keyed by pipeline version and skipped when present (live tests) |
| R-DISC-01 | PRODUCT_DISCOVERY.md with all 11 listed parts, answers to 2.6 questions | 1 | docs | DONE | Doc review | All parts present |
| R-DISC-02 | SOLUTION_DESIGN.md: flow steps with input/output/logic/component/failures/validation; 8 Mermaid diagrams; challenge section | 2 | docs | DONE | Doc review + independent review | 6 review issues incorporated; real-data calibration |
| R-UX-01 | Frontend-design skill researched, installed under .claude/skills/frontend-design | 3 | .claude/skills | DONE | File present, license noted | SKILL.md + Apache-2.0 LICENSE.txt installed |
| R-UX-02 | DESIGN_SYSTEM.md (all 18 items of 4.5) | 3 | docs | DONE | Doc review + palette validator + contrast script | All items covered; measured contrast |
| R-UX-03 | UI_UX_SPECIFICATION.md: IA, screens A-I wireframes, flows, interactions, responsive rules | 3 | docs | DONE | Doc review | |
| R-UX-04 | Design prototype, critiqued | 3 | design/prototype | DONE | Screenshots at 1600/1100/900/390 | 2 iterations; open items carried to Phase 11 |
| R-ARCH-01 | TECHNICAL_ARCHITECTURE.md: stack, schema, ER, API contracts, config | 4 | docs | DONE | Doc review | |

## SEC ingestion (MEP 6)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-SEC-01 | Ticker-to-CIK resolution and company search | 5 | sec/company_index.py | DONE | Live test against SEC | test_ticker_and_name_search passed |
| R-SEC-02 | Filing discovery: 10-K, relevant 10-Q, selected 8-K | 5 | sec/discovery.py | DONE | Live + unit test | 10-K/10-Q discovered; 8-K filtered to items 2.03-2.06, 4.02, 8.01 |
| R-SEC-03 | XBRL facts (companyfacts) | 5-6 | sec/companyfacts.py, processing | DONE | Live test | companyfacts (inferred precision) + inline facts (real decimals) |
| R-SEC-04 | Preserve all 14 provenance fields (name, CIK, ticker, form, accession, filing date, period, FY, source URL, primary doc URL, doc id, status, ingested-at) | 5 | models.Company/Filing/FilingDocument | DONE | Live record assertions | All fields persisted |
| R-SEC-05 | Throttling, retry, caching, duplicate prevention, idempotent ingestion, failure tracking | 5 | sec/client, jobs | DONE | Unit tests with fake transport + live re-run | 9 client tests, 4 queue tests, live idempotency + 404/502 tracking |
| R-SEC-06 | Configurable compliant User-Agent; no hardcoded credentials | 5 | config.py | DONE | Unit test | UA from SEC_USER_AGENT; rps capped at 9 |

## Document processing (MEP 7)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-DOC-01 | Section identification: Items 1, 1A, 1B, 7, 7A, 8, notes | 6 | processing/sections.py | DONE | Unit + 7 real filings + live test | All key Items found; notes split; TOC and cross-reference handling |
| R-DOC-02 | Preserve original wording and source location | 6 | processing/html.py | DONE | Offset round-trip test | Block, row and fact offsets re-slice exactly |
| R-DOC-03 | Tables keep rows, columns, captions, periods, units, currency, negatives, %, footnotes | 6 | processing/tables.py | DONE | Unit + real Apple debt table | Header text approximate on misaligned colspans (documented) |
| R-DOC-04 | XBRL extraction | 6 | processing/html.py (inline), sec/companyfacts.py | DONE | Live test | Inline facts with decimals, sign, scale, dimensions, spans |
| R-DOC-05 | Numeric normalization: currency, scale words, %, signs/parentheses, periods, fiscal-year differences | 6 | processing/numbers.py | DONE | Unit tests | Fiscal years from DEI |

## Claims (MEP 8)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-CLM-01 | 9 claim categories | 7 | claims/lexicon.py, claims/extractor.py | DONE | Unit + inspection | Primary + secondary types; informal 40-claim checks in PHASE_STATUS |
| R-CLM-02 | 18 claim fields incl. scope, conditions, modality, confidence | 7 | claims/extractor.py, models.Claim | DONE | Unit + live | Numbers carry basis, role (level/change), period, tolerance, linked XBRL fact |
| R-CLM-03 | Distinguish fact / expectation / estimate / opinion / conditional / forward-looking | 7 | claims/extractor.classify_modality | DONE | Unit tests | Six modalities |
| R-CLM-04 | Validate extracted outputs; context kept | 7 | claims/extractor.validate | DONE | Live traceability test | Drafts failing offset/number/schema checks are rejected and counted; paragraph kept as passage |

## RAG and retrieval (MEP 9)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-RAG-01 | Embeddings + vector index | 8 | retrieval/embeddings.py, retrieval/index.py | DONE | Live test | MiniLM 384-d normalized vectors per claim with model name; brute-force cosine per filing (hundreds to low thousands of claims) |
| R-RAG-02 | Hybrid: semantic + keyword + metadata + entity + period + numeric filters | 8 | retrieval/hybrid.py, retrieval/topics.py | DONE | Unit + live | Dense + FTS5 BM25 fused by RRF; claim-type, subject and section boosts; relevance floor; per-hit reasons. Period and numeric filters applied downstream and tested: test_pairing_respects_basis_and_period, test_principal_vs_carrying_same_date_is_never_numerical_inconsistency, test_respectively_gives_restatement_check_and_change, test_fiscal_year_resolves_to_company_calendar |
| R-RAG-03 | Cross-year claim alignment | 8 | alignment/align.py | DONE | Unit + live; labelled eval in Phase 13 | One-to-one, threshold 0.62, ambiguity margin 0.03 |
| R-RAG-04 | Explicit insufficient-evidence result | 8-9 | engine | DONE | Unit test | Topic with no hits in a year yields an Insufficient Evidence finding with the retrieval trace (test_empty_topic_year_gives_insufficient_evidence); ambiguous alignment also yields it |
| R-RAG-05 | Retrieved text treated as untrusted | 9 | llm/ | DONE | Injection test | Filing text only in nonce-tagged data blocks, forged tags neutralised, injection markers flagged; outputs schema-validated and quote-verified; misconduct assertions rejected (tests/unit/test_llm.py) |

## Contradiction engine (MEP 10)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-ENG-01 | Hybrid engine, not one LLM call | 9 | engine/ | DONE | Code review + tests | Rules + deterministic numeric + temporal relation + optional NLI; the LLM only explains verified findings and cannot change category or status |
| R-ENG-02 | 6 finding categories | 9 | engine/ | DONE | Unit tests per category | One unit test per category plus synthetic end-to-end run; live Apple debt and cybersecurity runs |
| R-ENG-03 | 10 context checks (business change, repayment, risk change, revised estimates, accounting changes, restatements, period differences, definitions, new circumstances, subsidiaries/segments) | 9 | engine/context | DONE | Unit tests | All 10 checks recorded on every finding with performed/found/evidence/note (test_all_ten_checks_always_recorded) |
| R-ENG-04 | Debt 100 -> 70 recognized as possible repayment | 9 | engine | DONE | Named unit test | test_r_eng_04_debt_100_to_70_is_possible_repayment (with and without a repayment fact) and the synthetic run; live: Apple term debt 'Possible repayment ... reconciles' |
| R-ENG-05 | Finding output has all 15 fields | 9 | models, API | DONE | Schema test | test_r_eng_05_every_finding_carries_the_15_fields on stored findings; API shape checked in Phase 10 |
| R-ENG-06 | Confidence not presented as calibrated probability | 9, 11 | engine, UI | DONE | UI review | Signal is a labelled heuristic (low/medium/high, components stored), not a probability; UI shows the words and the components, never a percentage (screens `ev-*.png`, Phase 14 visual audit) |

## Review (MEP 11)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-REV-01 | Review queue | 10-11 | API, UI G | DONE | E2E | GET /api/review-queue tested in test_full_workflow_review_rerun_and_report; the Review queue screen is driven by keyboard in app-flows.mjs (J, K, L, toast Undo; 13 of 13, also on the fresh clone) |
| R-REV-02 | Confirm / reject / legitimate change / not comparable / needs investigation / comment | 10 | review/ | DONE | Unit transitions + E2E | review/service.py: 6 statuses, actions status/comment/undo, any-to-any transitions, expected_status optimistic check (conditional UPDATE, 409 when stale); unit API tests and live Apple workflow |
| R-REV-03 | Persist action, timestamp, previous status, new status, notes | 10 | review_events | DONE | Integration test | Append-only review_events (SQLite triggers block update/delete; test_discard_partial_removes_failed_run_rows_but_review_history_stays_append_only) with action, actor, timestamp, previous/new status, note; carried to later runs by fingerprint; a review sent to a superseded run's finding lands on the latest run's finding (unit + live) |
| R-REV-04 | AI candidates visually distinct from analyst-confirmed | 11 | frontend/src/components/ui/badges.tsx, review.tsx | PASS | Screenshots | Unreviewed is an outline chip, analyst decisions a solid stamp; AI text sits in a dashed panel labelled Advisory and "Not reviewed by an analyst" (design/screens/ai-explained.png) |

## Architecture, DB, API (MEP 12-13)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-ARC-01 | Separated modules (12 listed) | 4-10 | backend packages | DONE | Code review | Packages: sec, processing, claims, retrieval, alignment, engine, llm, review, reports, jobs, api, settings_store |
| R-ARC-02 | Persistent jobs, retry, provider abstraction | 5, 10 | jobs/, llm/ | DONE | Tests | Persistent jobs with dedupe, retry with backoff, recovery of interrupted jobs (Phase 5); run jobs retry-safe (test_run_handler_is_retry_safe); AI provider abstraction with six adapters and a registry (R-AI-02) |
| R-ARC-03 | Env config, structured logging | 4-5 | config, logging | DONE | Test | pydantic-settings from environment/.env; JSON logs with secret redaction (test_logs_redact_secrets_and_settings_never_return_them) |
| R-DB-01 | 14 entities with keys, constraints, indexes; migrations | 4-5 | models, alembic | DONE | Migration round trip | upgrade/downgrade/upgrade OK |
| R-DB-02 | Version-aware, history not overwritten | 4-10 | models | DONE | Test | Runs, findings and review events are append-only per run (`test_engine.py::test_rerun_and_later_reviews_leave_the_earlier_run_unchanged`; append-only triggers tested on SQLite and PostgreSQL); claims are stored per extractor version and older versions are kept (c2 to c10 side by side in the development database); filings reprocess when `EXTRACTOR_VERSION` changes (`requeue_stale`) |
| R-API-01 | 13 API groups | 10 | api/ | DONE | API tests | All 13 groups under /api (37 OpenAPI paths since /ai/status): health, company search, discovery, ingestion, jobs, filings/sections/tables/facts, claims, topics, investigations (runs, ledger, report, archive), findings, evidence, reviews + queue, dashboard, settings, usage. Unit tests (tests/unit/test_api.py) and live workflow (tests/integration/test_api_live.py); real uvicorn start on 8020 checked |
| R-API-02 | Validation, pagination, errors, status codes, OpenAPI docs | 10 | api/ | DONE | API tests | One error shape for 400/401/404/409/429/502/503/500 (one test each); pagination with page_size <= 200; Pydantic request validation; OpenAPI at /api/docs |

## AI providers and API hardening (final execution directive, 2026-12-21)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-AI-01 | Research free/low-cost providers from official docs; evaluation document | 10 | docs/AI_PROVIDER_EVALUATION.md | DONE | Doc review | Gemini, Groq, OpenRouter, Mistral, Ollama, Anthropic; facts tagged doc / observed / unverified; selection Gemini primary, Groq fallback |
| R-AI-02 | Provider abstraction and adapters; no mandatory Anthropic dependency | 10 | llm/provider.py, http_provider.py, gemini_provider.py, openai_compat_provider.py, ollama_provider.py, anthropic_provider.py | DONE | Unit (captured responses) + real calls | tests/unit/test_ai_providers.py; app imports and runs without the anthropic package; real Gemini and Groq explanations validated (test_real_explanation_passes_validation) |
| R-AI-03 | Task-aware model selection; no LLM where deterministic is more reliable | 10 | llm/registry.py TASKS, explain.py tiers | DONE | Unit | Extraction, classification, alignment, numeric, categorisation, evidence are "deterministic"; strong tier for potential contradiction and numerical inconsistency only |
| R-AI-04 | Env configuration and .env.example | 10 | config.py, .env.example | DONE | Script check | Every key in .env.example resolves to a Settings field or alias (checked 2026-12-21) |
| R-AI-05 | Failure handling: invalid key, rate limit, quota, downtime, network, timeout, malformed output, unsupported model | 10 | error kinds, http_provider.py, registry.complete_with_chain, explain.py | DONE | Unit + real | Unit test per kind with captured bodies; real: invalid Gemini/Groq keys -> auth, Gemini 503 -> unavailable, Gemini 404 retired model, Mistral 402 -> billing, dropped connection -> network |
| R-AI-06 | Never fabricate; frontend told when AI is unavailable | 10-11 | explain.py, /api/ai/status, /explain 503, AiIndicator, AiPanel | PASS | API tests + screenshots | 503 with reason and no call when unavailable; failure stored as status failed with error_kind. UI: off and unavailable states in the top bar and the panel with the server's reason, no button and no substitute text (design/screens/ai-off-1600.png, ai-unavailable-1600.png) |
| R-AI-07 | Token limits, caching with version invalidation, per-provider usage, cost tracking | 10 | explain.input_hash, usage.py, model_usage | DONE | Unit | Cache reused only on identical input hash (provider, models, prompt, extractor, pipeline, reasoning, output limit, package); usage per provider with error_kind; free billing 0, unknown price none |
| R-AI-08 | Real verification of the primary provider | 10 | tests/integration/test_ai_live.py | DONE | Real API | Gemini cheap tier passed every run; strong tier 3 of 5 calls (503 or timeout otherwise, mitigated by chain, deadline, Groq fallback); Apple finding explained via the API. OpenRouter, Ollama, Anthropic BLOCKED (no key / not installed) |
| R-AI-09 | Keys never reach the frontend, logs or the repository | 10 | logging_setup.register_secrets, settings_store.describe, .gitignore | DONE | Unit + real | Exact-value redaction test; /api/settings and /api/ai/status report booleans only (no key patterns in a real response); .env git-ignored |
| R-RATE-01 | Identity-based rate limiting, no spoofable headers, Retry-After | 10 | api/identity.py, main.py guard | DONE | Unit | tests/unit/test_identity_and_idempotency.py: separate session buckets, address ceiling against cookie minting, forged cookie refused, XFF ignored unless from a trusted proxy, per-analyst tokens, Retry-After; real server (`python -m app` and plain uvicorn): spoofed XFF gives 200 200 429 |
| R-RATE-02 | Duplicate submissions handled | 10 | review/service.py request_id, Idempotency-Key | DONE | Unit (threads) | Replay returns the same event; other finding 409; bad key 400; 6 concurrent posts with one key -> one event |
| R-CONC-01 | Reviews during active runs and AI calls: no 500, no lost decision | 10 | engine/run.py, api/errors.py | DONE | Unit (real threads, WAL SQLite) | tests/unit/test_concurrency.py (4 tests); lock-hold regression proven by removing the fix; lock timeout -> 503 busy with Retry-After |

## Frontend (MEP 4.6-4.11)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-FE-01 | Screens A-I implemented against real API | 11 | frontend/src/pages | PASS | Screenshots + flow scripts | 15 routes against the real backend; write paths of every screen exercised end to end (app-flows, app-e2e with a second company from SEC); docs/FRONTEND_VISUAL_AUDIT.md |
| R-FE-02 | Evidence comparison workspace with all 10 listed elements | 11 | frontend/src/pages/Evidence.tsx | PASS | Screenshots | Source text, highlights, filing dates, fiscal periods, section, SEC links, figures, AI interpretation (advisory), contextual explanations; plus blackline and why matched |
| R-FE-03 | Loading, skeleton, empty, error states; validation; async feedback | 11 | frontend/src/components/ui/feedback.tsx | PASS | Screenshots + flows | Skeletons, empty states, error panel with cause and retry countdown, field validation (new investigation, settings), toasts with Undo, 409 conflict panel |
| R-FE-04 | Responsive desktop/laptop/tablet/mobile | 11, 14 | frontend | PASS (Phase 11) | Screenshots at 4 widths | 15 routes at 1600, 1100, 900, 390 px; Phase 14 re-audits |
| R-FE-05 | Keyboard nav, focus states, reduced motion | 11, 14 | frontend | DONE | app-a11y.mjs, app-flows.mjs | 14 screens: one h1, landmarks, named controls, no positive tabindex, 45-stop keyboard walk with visible focus, skip link first, dialog focus return, contrast pairs (25 of 25, 2026-12-22); decision keys, J/K and Ctrl K in the flow scripts; reduced-motion CSS present |
| R-FE-06 | No fake numbers; all data from backend | 11 | frontend/src/api | PASS | Code review | Every figure comes from API responses; types in src/api/types.ts were written from real responses |
| R-FE-07 | Three visual QA passes with screenshots | 11, 14 | docs/FRONTEND_VISUAL_AUDIT.md | PASS (Phase 11) | Screenshots | Four passes; 24 issues found and fixed, known limits recorded |

## Testing, evaluation, security, delivery (MEP 15-20)

| ID | Requirement | Phase | Component | Status | Verification method | Result |
|---|---|---|---|---|---|---|
| R-TST-01 | Unit tests (12 areas listed in 15) | 5-12 | backend/tests/unit | DONE | pytest output | 173 passed on SQLite and on PostgreSQL 17.2 (2026-12-22); area-to-file map in docs/TESTING.md |
| R-TST-02 | Integration tests (8 areas) | 5-12 | backend/tests/integration | DONE | pytest -m live output | Real SEC: 14 passed on SQLite (121 s) and on PostgreSQL (156 s), 2026-12-22; map in docs/TESTING.md |
| R-TST-03 | E2E real journey (10 steps) | 12 | design/prototype/app-e2e.mjs, app-search.mjs, app-flows.mjs | DONE | Script output | Twice back to back: Nike (never ingested; fetched and processed through the UI) 15 of 15, Microsoft 15 of 15; search 4 of 4; evidence and review flows 13 of 13; step map in docs/TESTING.md |
| R-TST-04 | 18 critical edge cases | 5-12 | backend/tests | DONE | Named tests | All 18 mapped to named tests in docs/TESTING.md; 6 written in Phase 12 (test_edge_cases.py) |
| R-EVL-01 | Labeled dataset, 7 case types, synthetic and real clearly labelled | 13 | evaluation/ | DONE | Dataset files | `evaluation/synthetic/cases.jsonl`: 40 SYNTHETIC cases over all 7 case types (6 each, insufficient evidence 4); REAL: 205 Costco, Target and Starbucks pairs plus one-sided items, blind labels committed before predictions (`evaluation/real/`, LABEL_GUIDE.md); retrieval pool of 103 labelled statements; DATASET_CARD.md |
| R-EVL-02 | Precision, recall, F1, alignment, numeric fidelity, retrieval, evidence coverage, class-level | 13 | evaluation/ | DONE | Eval report | docs/EVALUATION_REPORT.md: P/R/F1 and class-level tables per set (held-out and development kept apart), alignment precision 1.00 (0 of 205 misaligned), numeric fidelity 1,407 of 1,407 figures at stored offsets and XBRL agreement, retrieval P@k/recall/nDCG on a pooled set, evidence coverage 79 of 79, baselines on the same items, error analysis; contradiction and numerical inconsistency measured on SYNTHETIC only (absent from the real sets, stated) |
| R-SECU-01 | Env secrets, input validation, secure logging, API protection, timeouts, rate limit, sanitization, prompt-injection defenses, LLM output validation | 5-14 | backend | DONE | Tests + audit | Env-only secrets, redacted logs, settings API reports only whether secrets are configured, optional bearer token, 127.0.0.1 bind, CORS to the dev origin, identity-based rate limits with trusted-proxy handling (R-RATE-01), idempotent reviews, request validation, LIKE-escaped search, escaped HTML report with CSP, LLM data blocks (engine wording too, prompt p3) and output validation. Phase 14 audit: gitleaks, bandit, npm audit clean or explained; starlette advisories recorded and not upgraded by owner decision (docs/FINAL_TECHNICAL_AUDIT.md, Security PARTIAL for that reason) |
| R-SECU-02 | Never assert fraud | 1-11 | copy, engine | DONE | Copy review | Engine titles and explanations, LLM validation (direct, hedged and new accusation forms rejected; `test_audit_findings.py`) and report disclaimer checked by tests; a grep over frontend/src finds no accusation wording; short labels keep "Potential" and "candidate" |
| R-AUD-01 | FINAL_TECHNICAL_AUDIT.md matrix with 20 areas | 14 | docs | DONE | Doc | docs/FINAL_TECHNICAL_AUDIT.md: 20 areas (18 PASS, 2 PARTIAL with root cause: contradiction logic, no real contradictions in the labelled data; security, dependency advisories by owner decision), 13 independent findings fixed with regression tests, fresh-clone run |
| R-DEL-01 | README, setup, .env.example, migrations, test instructions, demo workflow, eval report, audit, limitations | 15 | repo | DONE | Fresh-setup run | README (setup from the lock file, ports, models, tests, demo, evaluation, docs); a fresh clone (e0cc838) set up with those steps on ports 8030 and 5190 passed app-e2e, app-search, app-flows and app-a11y; app-demo 10 of 10 (docs/FINAL_TECHNICAL_AUDIT.md, Fresh clone) |

## Definition of Done (MEP 19)

| # | Criterion | Requirement IDs | Status |
|---|---|---|---|
| 1 | Search real SEC company | R-SEC-01, R-FE-01 | DONE (app-search 4 of 4; app-e2e on the fresh clone) |
| 2 | Retrieve real filings | R-SEC-02 | DONE (live SEC suite; app-e2e fetched Microsoft's filings into an empty database) |
| 3 | Store and process filings | R-SEC-05, R-DOC-01 | DONE (22 of 22 filings reprocessed for c10; fresh clone processed 3) |
| 4 | Sections and tables preserved | R-DOC-01..03 | DONE |
| 5 | Structured claims | R-CLM-01..04 | DONE |
| 6 | Cross-year alignment | R-RAG-03 | DONE |
| 7 | Potential contradictions generated | R-ENG-02 | DONE |
| 8 | Values compared with context | R-ENG-03, R-ENG-04 | DONE |
| 9 | Findings carry source evidence | R-ENG-05 | DONE |
| 10 | Analyst can review | R-REV-01..02 | DONE (review queue and evidence page by keyboard, app-flows 13 of 13) |
| 11 | Decisions persist | R-REV-03 | DONE |
| 12 | Frontend exceptional and complete | R-FE-01..07 | DONE (16 routes at four widths, docs/FRONTEND_VISUAL_AUDIT.md; app-a11y 25 of 25) |
| 13 | Backend and frontend together | R-FE-01, R-TST-03 | DONE (browser scripts against the real API, also on a fresh clone) |
| 14 | Edge cases tested | R-TST-04 | DONE (docs/TESTING.md, critical edge cases; 211 unit tests) |
| 15 | Evaluation produces measurable results | R-EVL-01..02 | DONE (Phase 13, docs/EVALUATION_REPORT.md) |
| 16 | Independent audit done | R-AUD-01 | DONE (docs/FINAL_TECHNICAL_AUDIT.md) |
| 17 | Reproducible setup | R-DEL-01 | DONE (fresh clone set up with the README's steps) |
| 18 | Limitations documented | R-DEL-01 | DONE (FINAL_TECHNICAL_AUDIT.md, Remaining limitations; EVALUATION_REPORT.md section 9; MODEL_CARD.md) |

