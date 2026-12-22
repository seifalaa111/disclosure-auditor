# Final technical audit (Phase 14)

Date: 2026-12-22. Code audited: commits 01cea18 (before fixes) to the commit that adds this file. Every figure below
comes from a command run on that date; the dated log is in `docs/PHASE_STATUS.md`.

Statuses are the spec's: PASS (verified with supporting evidence), PARTIAL (implemented, verification incomplete),
FAIL (incorrect or broken), NOT IMPLEMENTED (missing).

## How the audit was done

1. An independent review. A separate agent with read-only tools (Read, Grep, Glob; `.claude/agents/code-auditor.md`)
   was given the spec's section 18 questions and no access to earlier conclusions. It reported 13 findings. Each was
   checked against the code before anything was changed, and each fix has a regression test that runs the auditor's
   trigger (`backend/tests/unit/test_audit_findings.py`). The seven engine triggers (segment, pairing, dated event,
   remediated weakness, idiom, repayment, scale) were also run against the 01cea18 code, extracted with `git archive`,
   and each reproduced the wrong decision there; the other tests cover functions the fixes added.
2. Every test layer was rerun after the fixes: unit tests on SQLite and PostgreSQL, live SEC, live AI, the SYNTHETIC
   set, the browser scripts, and the evaluated investigations were re-run and rescored.
3. Static scans: bandit, pip-audit, npm audit, gitleaks over the whole history.
4. A fresh clone set up with the steps the README documents, on other ports, with an empty database and an empty
   model cache.

## Audit matrix

| Area | Status | Evidence | Issues |
|---|---|---|---|
| Product definition | PASS | `docs/PRODUCT_DISCOVERY.md`; the analyst journey runs end to end in the browser (`app-e2e.mjs`, all 15 checks, real Microsoft filings, on a fresh clone); findings start `unreviewed` and change only through analyst actions (`test_review.py`); a grep over the frontend and the report and engine code finds no assertion of fraud (only the report disclaimer and one code comment). | None open. |
| Architecture | PASS | `docs/TECHNICAL_ARCHITECTURE.md`. Import check: no module outside `app/api` imports the API layer; `app/llm` is imported only by `app/jobs/handlers.py`, so the deterministic engine never calls a model. Size by package (lines): engine 2,106, processing 1,290, llm 1,186, api 1,135, claims 865, sec 754, retrieval 547, jobs 438, alignment 360, reports 191, review 152. | None open. |
| SEC integration | PASS | Live suite on real EDGAR: 13 passed after the fixes (115 s; the fourteenth live test runs with the AI suite), and 14 of 14 on SQLite and PostgreSQL at 01cea18. 8 companies and 457 filings discovered in the development database; throttle at most 5 requests per second; the User-Agent comes from `SEC_USER_AGENT` with a generic default. | None open. |
| Document processing | PASS | Sections and tables kept with character offsets (`test_processing.py`, live processing tests). After the extractor change, 22 of 22 processed filings were reprocessed without a failure. | None open. |
| XBRL extraction | PASS | 25,016 inline facts stored. Of the 24,952 facts with a text span, 23,282 show a number that times 10^scale equals the tagged value, 1,670 show no digits (a word or a dash), 0 disagree. Since this audit, the evidence check enforces that agreement. | None open. |
| Claim extraction | PASS | Unit tests in `test_claims.py`, `test_edge_cases.py`, `test_eval_regressions.py`; per-version changes are listed in `EXTRACTOR_VERSION`. Fixed in this audit: ", net" before "net sales" or "net income" was read as a net basis (extractor c9, then c10 with word boundaries). Against c8, c10 changed the basis of 7 of 16,667 stored claims' figures, all of the "$60.46 billion net income" or "$3.20 billion net proceeds" form, where "net" names the measure. | None open. |
| RAG retrieval | PASS | Held-out retrieval precision: Costco capital returns 0.78, Costco debt 0.93, Target debt 0.90, Starbucks debt 0.98 (`EVALUATION_REPORT.md` section 2); keyword only and meaning only against hybrid in section 5. Every retrieved passage keeps its document and offsets. | None open. |
| Claim alignment | PASS | 0 of 205 labelled real pairs misaligned (held-out). | None open. |
| Contradiction logic | PARTIAL | SYNTHETIC set: NLI assisted finds 5 of 6 genuine contradictions, rules only 0 of 6; 2 false alarms among 21 cases not worth surfacing. Audit fixes 1, 3, 4 and 5 below. | The 205 labelled real pairs contain no genuine contradiction, so precision and recall on real contradictions cannot be measured. This is a property of the data (companies rarely contradict their own filings), not a defect that code can fix; the gap is stated in `EVALUATION_REPORT.md` section 9. |
| Numerical validation | PASS | Deterministic comparison with unit, scale, currency, period, basis, role and scope checks (`test_numeric.py`, `test_engine.py`); change-threshold sweep in `EVALUATION_REPORT.md` section 2. Audit fixes 1, 2, 6 and 7 below. | None open. |
| Evidence provenance | PASS | Every claim quote is re-sliced from the stored document before a finding is saved (`test_edge_cases.py::test_evidence_that_does_not_re_slice_from_the_filing_is_dropped`); inline fact evidence must also show the tagged value; figures with no text location abstain (audit fix 8). | None open. |
| Database | PASS | The same 211 unit tests pass on SQLite (WAL, FTS5) and PostgreSQL 17; Alembic migrations to head on an empty database in the fresh clone; review history is append-only through triggers on both; a re-run and later reviews leave earlier runs unchanged (`test_engine.py::test_rerun_and_later_reviews_leave_the_earlier_run_unchanged`). | None open. |
| API | PASS | `test_api.py` (contract, error shape, idempotency keys, rate limits with Retry-After, no trust of forwarded headers except from `TRUSTED_PROXIES`); exercised by every browser script. | None open. |
| Frontend functionality | PASS | Browser scripts against the real API: app-e2e 15 of 15, app-flows 13 of 13, app-search 4 of 4, app-a11y 25 of 25 (all four on the fresh clone), app-progress 2 of 2 and app-ai 3 of 3 (a real Gemini explanation through the UI) on the development instance. Two scripts assumed Apple's filings were stored; they now use any processed 10-K. | None open. |
| Frontend visual quality | PASS | 64 screenshots (16 routes at 1600, 1100, 900 and 390 px) in `design/screens/`, reviewed in `docs/FRONTEND_VISUAL_AUDIT.md`. Four layout defects found in this audit were fixed: the settings usage table, the runs ledger, the filings company column, and the investigation summary band, whose six category labels overlapped between 1280 and 1599 px (a width the screenshot set did not cover; checked at 1280, 1440 and 1600 after the fix). | The visual judgement is the build agent's and the design reviewer agent's; no outside user test. |
| Responsiveness | PASS | No horizontal page overflow on 15 routes at 390 px; no table needs side-scrolling at 1600, 1280, 1100 or 900 px; the summary band uses six columns only from 1600 px. At 390 px three wide tables scroll inside their own box (runs ledger, filings, settings usage), which is intended. | None open. |
| Accessibility | PASS | `app-a11y.mjs`, 25 of 25: one h1 per screen, landmarks, no positive tabindex, no duplicate ids, every control named, a 45-stop keyboard walk with visible focus, dialog focus return, text contrast. | Automated checks only; no session with a screen reader. |
| Security | PARTIAL | Keys only in the git-ignored `.env`, reported as booleans; filing text in delimited data blocks, model output schema- and quote-validated (`test_llm.py`, audit fixes 10 and 11); gitleaks over all commits: 2 hits, both deliberate test fixtures; npm audit 0; bandit: 1 medium (B608, a false positive, see below) and 5 low. A commit hook blocks staged `.env` files and key patterns. | pip-audit: starlette 0.52.1 has 5 published advisories (fixed in 1.0.1 to 1.3.1). Not upgraded: the owner set security hardening out of scope for this university project on 2026-12-22, and the upgrade means a new FastAPI major line. The tool is meant for local use on 127.0.0.1. |
| Integration tests | PASS | Live SEC 13 of 13 after the fixes (14 of 14 on SQLite and PostgreSQL at 01cea18); live AI with prompt p3: 9 passed, 1 skipped (an outage or quota is a skip, never a pass); browser scripts above, four of them on a fresh clone. | None open. |
| Model evaluation | PASS | Blind labels committed before predictions were opened; held-out accuracy Costco 0.88, Target 0.89, Starbucks 0.86; baselines on the same items; ablations; error analysis (`docs/EVALUATION_REPORT.md`, `DATASET_CARD.md`, `MODEL_CARD.md`). | One annotator (the build agent), 205 pairs; stated in the dataset card. |

## The independent review's findings and their fixes

| # | Finding (verified against the code) | Kind | Fix | Test |
|---|---|---|---|---|
| 1 | A figure limited to one segment or region ("Americas net sales") was compared with the consolidated figure. | Defect | Not comparable when only one statement is limited to a segment (`classifier.one_sided_segment`). | `test_a_segment_figure_is_not_compared_with_the_consolidated_figure` |
| 2 | Several same-key figures were paired by position, so a reordered sentence compared net sales with operating income. | Defect | Pair by equal value, then by the words before each figure, then by order (`numeric._by_label`). | `test_a_reordered_sentence_restates_nothing`, `test_figures_pair_by_what_they_measure_not_by_position` |
| 3 | "Not experienced any incidents" against a later "experienced one incident in November 2023" was a contradiction. | Defect | An event dated after the earlier period is a material change (`semantic.later_event_after`). | `test_an_event_dated_after_the_earlier_period_is_a_change_not_a_contradiction`, and the reverse stays a contradiction |
| 4 | In rules-only mode, "remediated and no longer exists" or "but not limited to" made a contradiction. | Defect | Idioms removed before matching; a statement asserting the occurrence is not the absence side; a later resolution is a material change. | `test_a_remediated_weakness_is_not_a_contradiction_in_rules_only_mode`, `test_idioms_with_not_are_not_absences` |
| 5 | NLI above 0.70 with a negation difference could turn a repayment clause into a contradiction; a failed NLI load fell back silently. | Risk | Resolution verbs ("repaid", "settled") make it a material change even when NLI agrees; a reason says when NLI was unavailable. | `test_a_repayment_with_an_nli_conflict_is_a_change_not_a_contradiction` |
| 6 | The stock split detector always received no ratio, so its not-comparable branch could not run. | Risk | The ratio the filer tagged (`StockSplitConversionRatio1`) is read from the filings in range. | `test_a_tagged_split_ratio_makes_a_per_share_difference_not_comparable` |
| 7 | "$2,183 million" in prose against "$2,183" in a table in millions could be a millionfold change. | Risk | Figures whose scales differ and whose values differ by exactly 10^3, 10^6 or 10^9 are not comparable. | `test_a_stated_scale_and_a_table_written_in_millions_are_not_compared_as_a_millionfold_gap` |
| 8 | A figure with no text location got a quote built from the data, exempt from verification. | Risk | When neither side nor an attached sentence locates the figures, the candidate becomes insufficient evidence with a reason. | `test_figures_without_any_text_location_abstain` |
| 9 | Fact evidence was verified against the text it was cut from (circular). | Note | The span must also show the tagged value. | `test_a_fact_span_must_show_the_tagged_value` |
| 10 | "Context checks performed" tested that the key existed, not its value. | Note | Tests the value. | covered by the engine tests |
| 11 | The title, explanation and reasons, which can repeat filing words, went to the model as trusted text and were not scanned. | Defect | They travel in a delimited data block R, are scanned for injection, and cannot be quoted; prompt version p3. | `test_filing_words_in_the_engine_title_travel_inside_a_data_block`, `test_untrusted_text_is_delimited_and_cannot_close_the_block` |
| 12 | The accusation filter missed "misrepresent", "misstate", "falsify", "bad faith", "hid" and hedged forms ("points to possible fraud"). | Risk | Added, with technical uses ("hidden XBRL fact") still allowed. | `test_hedged_or_new_accusation_words_are_rejected_even_when_the_evidence_mentions_fraud` |
| 13 | Short category labels "Contradiction" and "Numerical" dropped the hedge. | Note | "Potential contradiction" and "Numerical candidate". | checked in the screenshots |

Found while testing fix 2: the net-basis pattern described under Claim extraction (extractor c9, c10).

The review found no problem in these areas: similarity alone never makes a contradiction; claim evidence is re-sliced;
the system prompt is constant; output is schema- and quote-validated; the model cannot change a category or a status.

## Effect on the evaluation

The four evaluated investigations were re-run on the fixed engine (runs 52 and 53 Costco, 54 Target, 55 Starbucks)
and rescored as variant c10 (`evaluation/real/<company>/predictions_c10.jsonl`, `evaluation/results/*_c10_pairs.md`).

| Set | Items | Predictions changed against c8 | Pair accuracy | Surfacing P / R |
|---|---|---|---|---|
| Costco | 125 | 0 | 0.96 | 1.00 / 0.83 |
| Target | 68 | 0 | 0.93 | 1.00 / 0.67 |
| Starbucks | 102 | 0 | 0.93 | 0.50 / 1.00 |

Each new run produced exactly the findings of the run before it (same fingerprints, same categories), and the
SYNTHETIC set scores are unchanged (rules only 0.55, NLI assisted 0.675). The fixes close failure modes that the
labelled filings do not contain; their effect is shown by the regression tests, not by these numbers. The held-out
figures in `EVALUATION_REPORT.md` section 2 are unchanged and remain the ones to quote.

## Static scan detail

- bandit (8,392 lines): B608 at `retrieval/hybrid.py:83` is a false positive: the interpolated expression is the
  module constant `PG_FTS_EXPR` and the user's text is bound as a parameter. Low: B101 asserts at `db.py:58`,
  `engine/context.py:244`, `processing/numbers.py:181`; B311 at `llm/http_provider.py:66` (retry jitter, not
  security); B110 at `main.py:41`.
- pip-audit: starlette 0.52.1, advisories PYSEC-2026-161 (fixed in 1.0.1), 2280 and 2281 (1.1.0), 248 (1.3.0),
  249 (1.3.1). Not upgraded (owner decision above).
- npm audit: 0 vulnerabilities. gitleaks: 2 hits over all commits, both test fixtures (`test_ai_providers.py`, a fake
  key for the redaction test; `test_api.py`, a test token).

## Fresh clone

The repository was cloned into an empty folder (at e0cc838; the commit after it changes one regex and one CSS
breakpoint and rewrites the README with these same steps) and set up on other ports so the development instance kept
running: `py -3.12 -m venv .venv`, `pip install -r requirements.lock` (5 min 21 s), `npm install`
(20 s), `.env` from `.env.example` with `API_PORT=8030`, `CORS_ORIGINS=http://127.0.0.1:5190`, the generic
User-Agent and no AI keys, `alembic upgrade head` (3 s), the API with an empty model cache, and Vite with
`WEB_PORT=5190 API_PORT=8030`.

| Check | Result |
|---|---|
| Health with no AI key | `ai.available: false` with the reason "GEMINI_API_KEY is not set"; the app works without AI |
| app-e2e on Microsoft (CIK 0000789019), empty database | all 15 checks passed in 161 s, including fetching and processing 3 real 10-K filings and the MiniLM download (88 MB) |
| NLI model from an empty cache | downloaded and scored in 111 s (contradiction 0.999 on a test pair); it loads on first use, and none of the clone's 106 text pairs needed it |
| app-search, app-flows, app-a11y | 4 of 4, 13 of 13, 25 of 25 (after making two scripts independent of which company is stored) |
| app-demo (development instance, c10 engine) | 10 of 10: verified quotes, an abstention with its reason, a 20-F filer refused with 409 |

## Remaining limitations

- No genuine contradiction exists in the labelled real data, so the contradiction class is measured only on the
  SYNTHETIC set (controlled inputs written by the build agent).
- One annotator labelled all real pairs; agreement between annotators was not measured.
- Security hardening beyond what is listed is out of scope by the owner's decision of 2026-12-22.
- The Anthropic adapter is unit tested but was not called live (no credentials were provided); Gemini and Groq were.
- The baseline-before-advanced-technique requirement is met only partly: the baselines were measured after the engine
  existed, on the same items (`docs/NLP_PROJECT_REQUIREMENTS_CHECK.md`).
