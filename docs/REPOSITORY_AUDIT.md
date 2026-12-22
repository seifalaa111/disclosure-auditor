# Phase 0 - Repository and Environment Audit

Date: 2026-12-21. Auditor: implementation agent (Phase 0 of `docs/PHASE_STATUS.md`).

## 1. Existing repository

There is no existing implementation of the Financial Disclosure Contradiction Auditor.

Evidence:
- The specification (`Downloads/# MASTER EXECUTION PROMPT V2.txt`, 1663 lines) names no repository path.
- A search of the home directory to depth 3 for folders matching `disclos|contradic|edgar|auditor|financ` found only `Documents/GlobalCorp-FinanceTool` (an unrelated August 2026 bank-statement / iScore tool) and `open-design/design-templates/finance-report` (an unrelated design template).
- No folder created in the last weeks relates to SEC filings.

Conclusion: this is a greenfield build. The project lives in its own folder, `disclosure-auditor/`. Nothing existing is replaced or deleted.

The home directory itself is a git repository with thousands of untracked files. The project is not committed to it, and no commits are made unless the owner asks (same rule as the owner's other projects).

## 2. Environment findings (these shape Phase 4 decisions)

| Item | Finding | Consequence |
|---|---|---|
| Python | 3.14.0 is the default; 3.12.3 and 3.13 installed via `py` launcher | Backend venv uses 3.12: torch 2.15 CPU and sentence-transformers 6.3 are proven on 3.12 on this machine (another project's venv) |
| Node | v24.11.1, npm 11.9.0 | Vite + React + TypeScript frontend is viable |
| Docker | Client 29.7.2 installed, daemon not running | Starting Docker Desktop would auto-start the owner's other containers (n8n, ngrok, a team test server with a known restart-order conflict). Docker is not started by this project. |
| PostgreSQL | No local `psql` / server | Default database is SQLite (WAL, FTS5). See Phase 4 decision record. Phase 12 addendum: PostgreSQL support verified with a portable PostgreSQL 17.2 run from a scratch folder on port 5544 (no installer, no Docker); see TECHNICAL_ARCHITECTURE.md section 1. |
| SEC EDGAR | `https://www.sec.gov/files/company_tickers.json` -> 200 (790 KB); `https://data.sec.gov/submissions/CIK0000320193.json` -> 200 (163 KB) with a generic declared User-Agent | Real SEC integration is possible from this machine |
| Embedding model | `sentence-transformers/all-MiniLM-L6-v2` already in the local Hugging Face cache | Dense retrieval works offline |
| LLM credentials | `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` not set (process or user scope) | The LLM interpretation layer is optional, off by default and clearly labelled as disabled. Core detection must be deterministic plus local models. |
| Hardware | 15.7 GB RAM, Intel Iris Xe + GeForce MX450, CPU-only torch | Local models must be small (MiniLM-class embeddings, small NLI cross-encoder) |
| Ports in use | 8010 (owner's Veridoc public demo backend); 8000 is the owner's local app when running | This project uses 8020 (API) and 5180 (Vite dev). Only processes started by this project are ever stopped, matched by port. |

## 3. Privacy and compliance constraints

- SEC requires a declared User-Agent with a contact. The default is a generic product identifier. The real value comes from `SEC_USER_AGENT` in `.env`, so the owner's personal email is never sent unless they set it.
- SEC fair-access limit is 10 requests per second. The client throttles to 5 per second by default (configurable, hard-capped below 10).
- No credentials are hardcoded. `.env` is gitignored; `.env.example` documents every variable.

## 4. What needs to be built

Everything in the specification: SEC ingestion, document processing, XBRL facts, claim extraction, hybrid retrieval, cross-year alignment, contradiction engine, review workflow, API, frontend, evaluation, audit and delivery docs. Phases follow `docs/PHASE_STATUS.md` in order.

## 5. Early risks identified

1. Section detection in real 10-K HTML is the biggest parsing risk (tables of contents repeat every Item heading; formats vary by filer agent).
2. Financial tables in EDGAR HTML split `$`, `(`, `)` and `%` into separate cells; naive parsing corrupts negative values.
3. Similarity is not contradiction: across years, most differing statements are legitimate changes. Temporal reference extraction is required before any contradiction label.
4. Without an LLM key, explanation quality depends on deterministic templates; this is acceptable because the spec forbids LLM-only validation anyway.
5. Scope of 16 phases versus session context: `docs/PHASE_STATUS.md` is the resume point.

## Exit gate

"You understand what exists and what needs to change." Status: PASS. Nothing exists; environment constraints are recorded above with evidence.

## Addendum (2026-12-21, final execution directive)

Re-audit after Phase 10, before the AI-provider change. What existed: the LLM layer had one real adapter (Anthropic SDK, imported at module load), `LLM_PROVIDER` choices none and anthropic, Claude model defaults, model validation by a Claude-specific pattern, and rate limiting per client address only. Nothing outside `backend/app/llm/`, config, settings_store and the API guard depended on the vendor, so the change was contained there; no existing behaviour or data was removed (`none` stays the default, the Anthropic adapter stays as an option, the migration only adds columns and relaxes `cost_usd_estimate` to nullable).

Environment findings for AI providers (measured on this machine): no ANTHROPIC, GEMINI, GROQ, OPENROUTER or MISTRAL key in the environment. With the owner's authorisation, existing Gemini, Mistral and Groq keys were found in two other local projects; they were copied into this project's git-ignored `.env` without printing their values. Ollama is not installed. Results: docs/AI_PROVIDER_EVALUATION.md.

Risk 4 above is revised: explanations can now come from a free provider, but the deterministic explanation remains the source of truth and is shown whenever the AI is unavailable.

