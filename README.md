# Financial Disclosure Contradiction Auditor

Compares a company's SEC annual reports (10-K) across years and surfaces candidate discrepancies for an analyst to
review: numerical inconsistencies, potential contradictions, material disclosure changes, omissions, and changes that
are not comparable. Every finding carries verbatim evidence with filing, section and character offsets. Findings are
candidates for review, never conclusions; the product does not assert misconduct.

Status: all 16 phases complete (Phase 15, final delivery). The phase log with real test output is in
[docs/PHASE_STATUS.md](docs/PHASE_STATUS.md); the final audit is [docs/FINAL_TECHNICAL_AUDIT.md](docs/FINAL_TECHNICAL_AUDIT.md).

## How it works

- SEC EDGAR ingestion (throttled to 5 requests per second, cached, declared User-Agent), section and table parsing,
  inline XBRL facts.
- Rule-based claim extraction, hybrid retrieval (MiniLM embeddings plus full-text search, fused by rank) and
  cross-year alignment.
- A deterministic contradiction engine: numbers are compared only after unit, scale, currency, period, basis and scope
  checks; an NLI model is one signal, never the decision.
- Persistent analyst review with an append-only history, carried over between runs.
- Optional AI explanations from a provider of your choice (Gemini, Groq, OpenRouter, Mistral, Ollama or Anthropic).
  They are advisory, quote-verified and never change a finding. Without a key the app works fully and says AI is off.

A walk-through with diagrams: [docs/explainer/index.html](docs/explainer/index.html).

## Set up and run

Requires Python 3.12 and Node.js 20.19+ or 22.12+. Commands are for Windows (`cmd`); on macOS or Linux use
`.venv/bin/python` and `cp`.

```
cd backend
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock      # exact tested versions (requirements.txt has the ranges)
copy ..\.env.example ..\.env       # set SEC_USER_AGENT to your app name and a contact address; AI keys are optional
.venv\Scripts\python -m alembic upgrade head
.venv\Scripts\python -m app        # API on http://127.0.0.1:8020, OpenAPI docs at /api/docs
```

In a second terminal:

```
cd frontend
npm install
npm run dev                        # http://127.0.0.1:5180, /api is proxied to the API
```

Then open http://127.0.0.1:5180, search a company (for example Microsoft), fetch its filings and start an
investigation. The first run downloads two models from Hugging Face: all-MiniLM-L6-v2 (about 90 MB, at the first
processed filing) and the NLI cross-encoder nli-deberta-v3-xsmall (at the first pair that needs it). Set `HF_HOME` to
choose where they are cached.

Other ports: set `API_PORT` and `CORS_ORIGINS` in `.env`, and start Vite with `WEB_PORT` and `API_PORT` set (for
example `set "WEB_PORT=5190" && set "API_PORT=8030" && npm run dev`).

SQLite is the default database (`data/auditor.db`). PostgreSQL: `pip install -r requirements-postgres.txt`, set
`DATABASE_URL=postgresql+psycopg://user@host:5432/db` in `.env`, then run the migrations.

## Tests

```
cd backend
.venv\Scripts\python -m pytest            # unit tests, no network (211)
.venv\Scripts\python -m pytest -m live    # real SEC EDGAR
.venv\Scripts\python -m pytest -m ai_live # real AI providers whose keys are in .env
```

Browser checks (`design/prototype/app-*.mjs`), the PostgreSQL run and what each layer proves are in
[docs/TESTING.md](docs/TESTING.md).

## Demonstration

[docs/DEMO.md](docs/DEMO.md) is a scripted walk-through with three moments: normal use with verified evidence, a case
where the engine abstains and says why, and a company the app cannot audit (a 20-F filer) refused with a clear message.
`node design/prototype/app-demo.mjs <outdir>` runs it and checks each step against the API.

## Evaluation

Measured on blind labels written before the predictions were opened (205 real sentence pairs from three companies'
10-K filings, plus 40 SYNTHETIC cases). Held-out pair accuracy: Costco 0.88, Target 0.89, Starbucks 0.86; 0 of 205
pairs misaligned. The labelled real data contains no genuine contradiction, so that class is measured only on the
SYNTHETIC set. Full report with baselines, ablations and error analysis:
[docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md), [dataset card](docs/DATASET_CARD.md),
[model card](docs/MODEL_CARD.md).

## Documentation

- [Product discovery](docs/PRODUCT_DISCOVERY.md), [solution design](docs/SOLUTION_DESIGN.md),
  [technical architecture](docs/TECHNICAL_ARCHITECTURE.md)
- [Design system](docs/DESIGN_SYSTEM.md), [UI/UX specification](docs/UI_UX_SPECIFICATION.md),
  [frontend visual audit](docs/FRONTEND_VISUAL_AUDIT.md) (screenshots of every screen at four widths in `design/screens/`)
- [AI provider evaluation](docs/AI_PROVIDER_EVALUATION.md)
- [Testing](docs/TESTING.md), [final technical audit](docs/FINAL_TECHNICAL_AUDIT.md)
- [Requirements traceability](docs/REQUIREMENTS_TRACEABILITY.md),
  [NLP course requirements check](docs/NLP_PROJECT_REQUIREMENTS_CHECK.md)
