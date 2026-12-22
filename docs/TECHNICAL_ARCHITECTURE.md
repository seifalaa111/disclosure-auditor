# Technical Architecture

Phase 4 deliverable. Implements `SOLUTION_DESIGN.md`. Constraints from `REPOSITORY_AUDIT.md`.

## 1. Technology stack and decision record

| Concern | Choice | Alternatives considered | Reason |
|---|---|---|---|
| Backend language | Python 3.12 | 3.14 (machine default) | torch / sentence-transformers wheels proven on 3.12 here |
| API | FastAPI + Pydantic v2 | Flask, Django | Typed contracts, automatic OpenAPI docs, validation |
| ORM / migrations | SQLAlchemy 2.0 + Alembic | raw SQL | Portable models, versioned migrations |
| Database | SQLite (WAL, foreign keys on, FTS5) by default; PostgreSQL supported | PostgreSQL + pgvector as the default | Docker cannot be started on this machine without disturbing the owner's containers, so the default needs no server. Models avoid SQLite-only types; the two dialect-specific pieces are in `app/schema_extras.py`: the keyword index (FTS5 on SQLite, a GIN index over `to_tsvector('english', subject || text)` queried with `to_tsquery` and `ts_rank_cd` on PostgreSQL) and the append-only review triggers (SQLite triggers; a PL/pgSQL trigger function raising SQLSTATE 23001). The job dedupe index is partial on both (`sqlite_where` and `postgresql_where`; the second was added to the initial migration in Phase 12, which SQLite ignores). Review posts and the engine's persist step lock the investigation row first; SQLite's database write lock had hidden that PostgreSQL needs it. **Verified on PostgreSQL 17.2 (Phase 12, 2026-12-22):** `alembic upgrade head`, `downgrade base`, `upgrade head` and `alembic check`; the full unit suite (173 passed) and the live SEC suite (14 passed) with `TEST_DATABASE_URL` (docs/TESTING.md). pgvector is not used: claim vectors are blobs on both databases, searched exactly in numpy. |
| Keyword search | SQLite FTS5 BM25 | Whoosh, Elasticsearch | Built in, no service |
| Vector search | numpy exact cosine over float32 vectors stored as blobs, cached per company in memory | FAISS, pgvector | Exact results, no extra native dependency, small corpus |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (384-d) | larger models | Already cached locally, CPU-fast; evaluated in Phase 13 |
| NLI signal | `cross-encoder/nli-deberta-v3-xsmall` (local) | LLM-only | Local and deterministic; contribution measured against rules-only in Phase 13 |
| HTML parsing | lxml | BeautifulSoup | Speed on 1.5 MB documents, XPath, namespaces for inline XBRL |
| HTTP client | httpx with own throttle and retry | requests | Timeouts, HTTP/1.1 keep-alive, testable transport |
| Jobs | DB-backed job table + one worker thread in the API process | Celery + Redis | No extra services; jobs persist; restart-safe (running jobs re-queued at startup) |
| AI explanations (optional) | Provider abstraction over plain `httpx` REST: `none` (default), `gemini`, `groq`, `openrouter`, `mistral`, `ollama`; `anthropic` via its optional SDK | one mandatory vendor or vendor SDKs | No paid key is required; core logic never depends on a model; see docs/AI_PROVIDER_EVALUATION.md |
| Frontend | React 19 + TypeScript + Vite | Next.js | Single-page analytical app served by FastAPI; no SSR need |
| Styling | Tailwind CSS v4 with CSS-variable tokens | CSS modules | Token-driven, matches design system |
| Primitives | Radix UI (Dialog, Select, Tabs, Tooltip, DropdownMenu, Toast, Checkbox, RadioGroup, Switch) | MUI | Accessible primitives, our own styling (shadcn approach) |
| Server state | TanStack Query | Redux | Caching, polling for job progress, mutations with invalidation |
| Routing | React Router | | URL-addressable views |
| Charts | Hand-built SVG with `d3-scale` / `d3-shape` | Recharts | One line chart and a matrix; full control over the specified marks |
| Icons | lucide-react | | Design system |
| Fonts | @fontsource Public Sans, Source Serif 4, IBM Plex Mono (self-hosted) | Google Fonts CDN | Offline, no third-party requests |
| Browser tests / screenshots | playwright-core driving installed Edge | full Playwright browsers | No browser download; reproducible |

## 2. Repository layout

```
disclosure-auditor/
  backend/
    app/
      config.py            settings from environment (.env)
      logging_setup.py     JSON structured logging, secret redaction
      db.py                engine, session, SQLite pragmas
      models.py            SQLAlchemy models (section 3)
      sec/                 client.py (throttle, retry, cache), company_index.py, discovery.py, companyfacts.py
      processing/          html.py (blocks, canonical text, inline XBRL facts), sections.py, tables.py, numbers.py, pipeline.py
      claims/              sentences.py, lexicon.py (types, modality, scope, subjects), temporal.py, extractor.py (typing, validation)
      retrieval/           embeddings.py, index.py, hybrid.py, topics.py
      alignment/           align.py
      engine/              numeric.py, semantic.py, temporal_relation.py, context.py, classifier.py, evidence.py, facts_track.py, text_track.py
      llm/                 provider.py (contract, error kinds, NoneProvider), http_provider.py (retry/deadline base), gemini_provider.py, openai_compat_provider.py (Groq, OpenRouter, Mistral), ollama_provider.py, anthropic_provider.py, registry.py (model chains, credentials, availability, status), prompts.py (system prompt, schema, data blocks), explain.py (validation, tiers, cache, provider fallback), usage.py
      api/identity.py      per-analyst tokens, signed session cookie, trusted-proxy client address, token buckets
      review/              service.py (state machine, events)
      reports/             export.py
      jobs/                queue.py, worker.py, handlers.py
      api/                 routers per resource, schemas.py, errors.py, security.py
      main.py              FastAPI app, static SPA serving
    alembic/               migrations
    tests/                 unit/, integration/ (live SEC tests marked `live`), fixtures/
    evaluation/            dataset/, run_eval.py
  frontend/                Vite app (src/components/ui, src/features/*, src/lib/api.ts)
  e2e/                     playwright-core journey scripts
  design/prototype/        Phase 3 prototype
  docs/
  data/                    runtime: sqlite db, raw cache (gitignored)
```

## 3. Data model

All tables have integer primary keys, `created_at`; foreign keys enforced (`PRAGMA foreign_keys=ON`). "Append-only" means the application never updates or deletes rows; for `review_events` this is also enforced by SQLite triggers.

| Table | Key columns | Constraints and indexes | History rule |
|---|---|---|---|
| companies | cik (char 10), name, tickers JSON, sic, sic_description, fiscal_year_end (MMDD), exchanges JSON, submissions_fetched_at | unique(cik) | Profile refreshed in place (not evidence) |
| filings | company_id, accession_number, form, filing_date, report_date, acceptance_datetime, fiscal_year, fiscal_period, fiscal_year_source, primary_document, items, is_inline_xbrl, index_url, primary_document_url, status, status_detail, last_error | unique(accession_number); index(company_id, form, fiscal_year) | Append-only per accession; a 10-K/A is a separate row |
| filing_documents | filing_id, url, sha256, byte_size, content_type, cache_path, fetched_at, canonical_text, processed_version, processed_at | unique(filing_id, url) | Raw bytes immutable in cache |
| filing_sections | document_id, pipeline_version, item_code, note_number, title, start_offset, end_offset, detection_method, confidence, ordinal, parent_id | index(document_id, pipeline_version, item_code) | New rows per pipeline version |
| financial_tables | document_id, section_id, pipeline_version, ordinal, start_offset, end_offset, caption, unit_text, scale, currency, column_headers JSON, rows JSON, footnotes JSON | index(document_id, pipeline_version) | Per version |
| financial_facts | company_id, filing_id, document_id, source (inline / companyfacts), concept, unit, value (decimal text), value_float, decimals, tolerance, tolerance_inferred, period_start, period_end, dims_key, dimensions JSON, context_ref, start_offset, end_offset, sign_negated, scale_attr, fiscal_year, fiscal_period, form, filed | unique(filing_id, source, concept, unit, period_start, period_end, dims_key); index(company_id, concept, period_end) | Append-only per filing |
| evidence_passages | document_id, section_id, pipeline_version, start_offset, end_offset, text | index(section_id) | Per version |
| claims | company_id, filing_id, document_id, section_id, passage_id, pipeline_version, fiscal_year, filing_date, section_code, claim_type, secondary_types, subject, predicate, text, text_hash, start_offset, end_offset, numbers JSON, unit, currency, period JSON, scope JSON, conditions JSON, modality, confidence | index(company_id, fiscal_year, claim_type); index(filing_id) | Per version |
| claims_fts | FTS5(text, subject) content=claims | | Rebuilt per insert |
| claim_embeddings | claim_id (PK, FK), model, dim, vector BLOB | | Per claim |
| investigations | company_id, title, topic_key, topic_query, fiscal_year_from, fiscal_year_to, filing_ids JSON, config JSON, archived_at | index(company_id) | Config changes create a new run |
| investigation_runs | investigation_id, run_number, status, stage, progress JSON, config_snapshot JSON (thresholds, model names, pipeline versions), counts JSON, error, started_at, finished_at | unique(investigation_id, run_number) | Immutable after finish |
| comparisons | run_id, kind, earlier/later claim_id, earlier/later fact_id, alignment_score, components JSON, temporal_relation, numeric JSON, semantic JSON, outcome, outcome_reason | index(run_id, outcome) | Immutable |
| findings | run_id, investigation_id, company_id, comparison_id, seq (display F-nnnn), category, topic, subject, title, earlier/later filing_id, earlier/later period JSON, explanation, explanation_source, contextual_reasons JSON, numeric_comparison JSON, signal, signal_score, signal_components JSON, evidence_coverage JSON, coverage_ratio, status, fingerprint, llm JSON | unique(run_id, fingerprint); index(investigation_id, status, category) | Immutable except cached `status` and the advisory `llm` JSON, which explain_run may set after persist; it never changes category, explanation, evidence or status |
| finding_evidence | finding_id, role (earlier / later / context), filing_id, document_id, section_id, start_offset, end_offset, quote, highlights JSON, verified, source_url | index(finding_id) | Immutable |
| review_events | finding_id, action (status / comment / carry_over / undo), previous_status, new_status, note, actor, created_at | index(finding_id, created_at); triggers block UPDATE and DELETE | Append-only |
| ingestion_jobs | kind, dedupe_key, status, attempts, max_attempts, payload JSON, result JSON, error, filing_id, run_id, next_attempt_at, started_at, finished_at | partial unique(dedupe_key) where status in (queued, running) | Kept as audit trail |
| model_usage | run_id, finding_id, provider, model, task, input_tokens, output_tokens, cost_usd_estimate, latency_ms, success, error | index(run_id) | Append-only |
| app_settings | key (PK), value JSON, updated_at | | Changes affect new runs only |

## 4. Component interfaces (internal)

- `sec.client.SecClient.get(url, *, kind) -> bytes` throttled (token bucket, default 5 rps, hard cap 9), retries on 429/5xx/timeouts with exponential backoff and `Retry-After`, disk cache by sha256(url) with TTL by kind (archives: forever; submissions/companyfacts: 12 h; tickers: 24 h).
- `sec.discovery.discover(cik, forms, fy_from, fy_to) -> list[FilingRef]`.
- `processing.html.parse_document(html: bytes) -> ParsedDocument(canonical_text, blocks, inline_facts, dei)`.
- `processing.sections.detect(blocks, canonical_text) -> list[Section]`.
- `processing.tables.parse_table(element) -> Table`.
- `claims.extractor.extract(section, document_meta) -> list[ClaimDraft]`; `claims.validate.validate(draft, canonical_text) -> list[str]` (errors).
- `retrieval.hybrid.search(company_id, query, fiscal_years, sections, k) -> list[Hit]`.
- `alignment.align(claims_a, claims_b, scorer) -> Alignment(pairs, unmatched_a, unmatched_b, ambiguous)`.
- `engine.classifier.classify(comparison) -> CandidateDecision(category | None, reasons, checks)`.
- `engine.evidence.verify(candidate, store) -> VerifiedFinding | Rejection`.
- `llm.provider.LLMProvider.complete_json(model, system, user, schema, limits, fallbacks[, deadline]) -> CallResult` (text, tokens, latency, request id, `error_kind`, `retry_after_s`, attempts). Adapters: Gemini, Groq, OpenRouter, Mistral, Ollama, Anthropic, None. `llm.registry.complete_with_chain(provider, models, ...)` tries each model of a chain and moves on only for kinds another model can avoid (unavailable, timeout, network, model_not_found, rate_limited, quota). `llm.explain.explain_finding(session, finding, provider, settings) -> dict` (validated, quote-verified result stored in `Finding.llm`; reused across runs only when the input hash matches; one call to `AI_FALLBACK_PROVIDER` when the primary fails for such a kind) and `explain_run(session, run)` (capped by `LLM_MAX_CALLS_PER_RUN`; stops at the first auth, billing, quota or not-configured result).
- `review.service.apply(session, finding_id, action, new_status=, note=, expected_status=, actor=, request_id=) -> ReviewResult` (event, target finding, whether it was resolved to the latest run). Status changes use a conditional `UPDATE ... WHERE status = expected_status` after taking the write lock; actions are status, comment and undo (an appended event restoring the previous status). With a `request_id` (the Idempotency-Key header), a repeat after the write lock returns the stored event (`replayed`) instead of appending a second one; the unique index `ux_review_events_request_id` backs this.

## 5. API contracts (REST, JSON, prefix `/api`, OpenAPI at `/api/docs`)

Errors use one shape: `{"error": {"code": "...", "message": "...", "details": {...}}}`. Codes: 400 `validation` (FastAPI request validation is mapped to it), 401 `unauthorized` (only when `API_TOKEN` or `API_TOKENS` is set; /api/health is exempt), 404 `not_found`, 409 `conflict` (stale review, active run, unprocessed filings, retrying a job that has not failed, report with no succeeded run), 429 `rate_limited` (mutating requests; see Rate limiting below; always with a `Retry-After` header), 502 `upstream` (SEC failure), 503 `unavailable` (embedding/NLI model cannot load, or no AI provider available for /explain, with the reason) and 503 `busy` (SQLite stayed locked past its busy timeout; nothing was saved; `Retry-After: 2`), 500 `internal`. List endpoints take `page` (1-based) and `page_size` (max 200) and return `{"items": [...], "page", "page_size", "total", "pages"}`. The frontend's TypeScript types are generated from `/api/openapi.json`, so this table is a summary and the OpenAPI document is the contract.

| Group | Endpoints |
|---|---|
| Health | GET /health (database, worker thread, LLM provider, whether the SEC User-Agent is still the generic default) |
| Company search | GET /companies/search?q=&limit= (SEC ticker index; `known` marks companies already fetched) ; GET /companies ; GET /companies/{cik} ; POST /companies/{cik}/refresh?fy_from= -> 202 with a `refresh_company` job (deduped per CIK) |
| Filing discovery | GET /companies/{cik}/filings?forms=&fy_from=&fy_to= (local database only, with processing status; 404 with a refresh hint before the first refresh) |
| Filing ingestion | POST /filings/ingest {cik, accessions[], process: bool} -> 202 with jobs (idempotent: an existing active job is returned) |
| Ingestion status | GET /jobs?status=&kind=&filing= ; GET /jobs/{id} ; POST /jobs/{id}/retry (failed jobs only) |
| Filing listing / details | GET /filings?cik=&form=&fiscal_year=&status= ; GET /filings/{accession} ; GET /filings/{accession}/sections ; GET /sections/{id}?with_text= ; GET /documents/{id}/text?start=&end= (at most 20000 characters) ; GET /filings/{accession}/tables ; GET /filings/{accession}/facts?concept= |
| Claims | GET /claims?filing=&section=&type=&modality=&q= (q is a literal substring) ; GET /claims/{id} |
| Topics | GET /topics |
| Investigations | POST /investigations -> 201 (needs at least two annual reports in range; reports `ready` and `unprocessed`) ; GET /investigations?cik=&include_archived= ; GET /investigations/{id} (`latest_run` is the newest succeeded run, whose findings are shown; `current_run` is the newest run of any status) ; DELETE /investigations/{id} (archives) ; POST /investigations/{id}/runs -> 202 (409 if archived, a run is active, or filings are unprocessed) ; GET /runs/{id} ; GET /investigations/{id}/ledger (each fingerprint across runs) ; GET /investigations/{id}/report?format=md or html&run= |
| Findings | GET /findings?investigation=&run=&category=&status=&signal=&include_not_comparable=&q=&sort= (latest succeeded run per investigation unless `run` is given; not-comparable excluded unless asked) ; GET /findings/{id} (15 output fields, `is_latest_run`, `latest_finding_id`) |
| Evidence | GET /findings/{id}/evidence?context_chars= (passages with surrounding text and `reverified_now`) |
| Analyst reviews | POST /findings/{id}/reviews {action: status or comment or undo, new_status?, note?, expected_status} -> 201 (a finding from a superseded run resolves to the latest run's finding). Optional `Idempotency-Key` header (8-64 of A-Z a-z 0-9 _ -): a repeat returns 200 with the same event and `replayed: true`; the same key on another finding is 409. With per-analyst tokens the actor is the token's name, whatever the body says ; GET /findings/{id}/reviews (history across runs) ; GET /review-queue?investigation=&sort=oldest or signal |
| AI explanation | POST /findings/{id}/explain?refresh= (advisory; stored on the finding; never changes category or status; 503 with the reason when no provider is available; a provider failure is stored as `status: failed` with its `error_kind`) ; GET /ai/status (provider, models per tier, availability, fallback, last call outcome, task map; no secrets) |
| Dashboard | GET /dashboard |
| Model configuration | GET /settings ; PUT /settings (only listed keys; secrets refused; values checked; nothing saved if any key fails) |
| Token and cost | GET /usage?run= ; GET /usage/summary (estimates, not a bill) |

Rate limiting (mutating requests only; reads are not limited). Each request is attributed to an identity, strongest first: the analyst named by a per-analyst bearer token (`API_TOKENS`), else a signed `da_session` cookie (HMAC-SHA256 with `SESSION_SECRET`, HttpOnly, SameSite=Strict, path /api; issued on the first response), else the client address. Each identity has its own bucket (`RATE_IDENTITY_BURST` 40, refilled at `RATE_IDENTITY_PER_S` 4 per second), so one analyst exhausting theirs does not affect another. Because a client can drop its cookie to get a fresh one, every request also draws from a ceiling bucket per client address (`RATE_GLOBAL_BURST` 400 at `RATE_GLOBAL_PER_S` 40). `POST /findings/{id}/explain` additionally draws from an AI bucket per identity (burst 6, 0.2 per second) to protect provider quota. The client address is the TCP peer; `X-Forwarded-For` is read only when the peer is listed in `TRUSTED_PROXIES`, and then the right-most address not in that list is used, because entries to its left are supplied by the client. Start the server with `python -m app`: plain uvicorn rewrites the peer from `X-Forwarded-For` for requests from 127.0.0.1 by default; if it is started that way anyway, a peer copied from the header is put in one shared bucket (`forwarded-unverified`) rather than given a fresh identity.

## 6. Configuration (.env)

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./data/auditor.db` | Database |
| `DATA_DIR` | `./data` | Cache and database location |
| `SEC_USER_AGENT` | `FinancialDisclosureAuditor/1.0 (research tool; contact: admin@example.com)` | Declared User-Agent; set your own contact |
| `SEC_MAX_RPS` | 5 | Throttle (hard cap 9) |
| `SEC_TIMEOUT_S` | 30 | Per-request timeout |
| `EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Dense retrieval |
| `NLI_MODEL` | `cross-encoder/nli-deberta-v3-xsmall` | Semantic signal |
| `AI_PROVIDER` (or `LLM_PROVIDER`) | `none` | none, gemini, groq, openrouter, mistral, ollama, anthropic |
| `AI_FALLBACK_PROVIDER` | `none` | Second provider tried once when the primary is overloaded, slow, rate limited or out of quota; never after an auth or billing failure |
| `GEMINI_API_KEY` (or `GOOGLE_API_KEY`), `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `MISTRAL_API_KEY`, `ANTHROPIC_API_KEY`, `AI_API_KEY` | unset | Provider keys; only the selected providers' are read. Never sent to the frontend, never logged (exact values are registered for redaction) |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Local Ollama server |
| `AI_MODEL_STRONG` / `AI_MODEL_CHEAP` / `AI_MODEL` | provider default chains (registry.py) | Comma-separated fallback chains; strong tier for potential contradictions and numerical inconsistencies, cheap tier for the rest. A model that does not belong to the active provider is ignored and reported in /ai/status |
| `AI_REASONING` / `AI_BILLING` / `AI_AUTO_EXPLAIN` | low / free / false | Reasoning effort; free records cost 0 (tokens still counted), paid estimates cost from published prices; explain automatically after each run |
| `AI_DEADLINE_S` / `LLM_TIMEOUT_S` / `LLM_MAX_RETRIES` / `LLM_MAX_RETRY_WAIT_S` | 45 / 25 / 2 / 20 | Whole-explanation time limit (primary gets 60 percent when a fallback is set), per-request timeout, retries per model, longest `Retry-After` honoured |
| `LLM_MAX_INPUT_TOKENS` / `LLM_MAX_OUTPUT_TOKENS` / `LLM_MAX_CALLS_PER_RUN` | 6000 / 2000 / 25 | Token limits (output includes any thinking tokens), call cap for automatic runs |
| `API_HOST` / `API_PORT` | 127.0.0.1 / 8020 | Bind address (local by default) |
| `API_TOKEN` | unset | If set, required as `Authorization: Bearer` on all `/api` calls except health |
| `API_TOKENS` | unset | Per-analyst tokens `name:token,...`; the name is the review actor and the rate-limit identity |
| `SESSION_SECRET` | random per process | Signs the session cookie |
| `TRUSTED_PROXIES` | empty | Peers whose `X-Forwarded-For` is honoured |
| `RATE_IDENTITY_BURST` / `RATE_IDENTITY_PER_S` / `RATE_GLOBAL_BURST` / `RATE_GLOBAL_PER_S` | 40 / 4 / 400 / 40 | Per-identity and per-address buckets for mutating requests |
| `CORS_ORIGINS` | `http://127.0.0.1:5180,http://localhost:5180` | Dev frontend |

## 7. Security architecture

- Secrets only from environment; never logged (log formatter redacts keys matching `key|token|secret|authorization`); settings API reports "configured: yes/no", never values.
- Binds to 127.0.0.1 by default; optional shared or per-analyst bearer tokens; CORS limited to the dev origin; identity-based rate limits on mutating endpoints (section 5); spoofable forwarded headers are ignored unless the peer is a configured proxy.
- Filing HTML is never rendered: only extracted text reaches the browser, where React escapes it. Scripts, styles and hidden content are dropped at parse time.
- LLM prompts carry filing text inside delimited `<filing_text_<nonce>>` data blocks (random nonce per call; forged opening or closing tags in the text are neutralised) with an instruction that block contents are untrusted data; responses must parse against a JSON schema, and every quote must be a verbatim substring of the provided evidence; otherwise the explanation is discarded and logged.
- All outbound calls have timeouts; SEC calls are rate-limited and retried with backoff.

## 8. Environment setup

```
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\alembic upgrade head
.venv\Scripts\python -m app    # uvicorn on API_HOST:API_PORT with its own proxy-header handling off (see Rate limiting)
cd ..\frontend
npm install
npm run dev        (port 5180, proxies /api to 8020)
```

## Exit gate

"Data relationships and component boundaries make sense." Every entity in MEP 13 is present (companies, filings, filing documents, sections, financial tables, financial facts, claims, evidence passages, embeddings, comparisons, findings, reviews, ingestion jobs, model usage); every API group in MEP 13 has endpoints; every component in MEP 12's separation list maps to one package. Status: PASS.
