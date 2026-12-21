# Financial Disclosure Contradiction Auditor

Compares a company's SEC annual reports (10-K) across years and surfaces candidate discrepancies for an analyst to review: numerical inconsistencies, potential contradictions, material disclosure changes, omissions and changes that are not comparable. Every finding carries verbatim evidence with filing, section and character offsets. Findings are candidates for review, never conclusions; the product does not assert misconduct.

Status: backend complete through Phase 10 (of 16); the frontend is in progress. The resume point and test log are in [docs/PHASE_STATUS.md](docs/PHASE_STATUS.md).

## How it works

- SEC EDGAR ingestion (throttled, cached, declared User-Agent), section and table parsing, XBRL facts.
- Rule-based claim extraction, hybrid retrieval (embeddings plus full-text search) and cross-year alignment.
- A deterministic contradiction engine: numbers are compared only after unit, scale, currency, period and scope checks; an NLI model is one signal, never the decision.
- Persistent analyst review with an append-only history, carried over between runs.
- Optional AI explanations from a provider of your choice (Gemini, Groq, OpenRouter, Mistral, Ollama or Anthropic). They are advisory, quote-verified and never change a finding; see [docs/AI_PROVIDER_EVALUATION.md](docs/AI_PROVIDER_EVALUATION.md).

## Run the backend

Requires Python 3.12.

```
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy ..\.env.example ..\.env      # then set SEC_USER_AGENT and, optionally, an AI provider key
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m app       # API on http://127.0.0.1:8020, docs at /api/docs
```

Tests: `.venv\Scripts\python -m pytest -q` (unit, no network). `-m live` runs against real SEC EDGAR; `-m ai_live` makes real calls to the providers whose keys are in `.env`.

## Documentation

- [Product discovery](docs/PRODUCT_DISCOVERY.md), [solution design](docs/SOLUTION_DESIGN.md), [technical architecture](docs/TECHNICAL_ARCHITECTURE.md)
- [Design system](docs/DESIGN_SYSTEM.md), [UI/UX specification](docs/UI_UX_SPECIFICATION.md)
- [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md)
