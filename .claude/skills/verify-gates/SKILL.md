---
name: verify-gates
description: Run every verification layer of the disclosure auditor (unit tests on SQLite and PostgreSQL, live SEC tests, frontend build, the browser gates against the running app) and record the real results. Use before declaring a phase PASS, before a release push, or after any change to the engine, API or frontend.
---

# Verify gates

Every command below is real; never report a layer as passing without its output. Record the command and the summary
line in `docs/PHASE_STATUS.md` (test results log) and, for the browser, in `docs/FRONTEND_VISUAL_AUDIT.md`.

## 1. Backend (from `backend/`, Python 3.12 venv)

```
.venv\Scripts\python -m pytest -q                 # unit: network blocked, AI keys blanked
.venv\Scripts\python -m pytest -q -m live         # real SEC EDGAR, throttled, SEC_USER_AGENT from .env
```

PostgreSQL: point `TEST_DATABASE_URL` at a database that holds nothing else (the fixture drops its `public` schema) and
run the same two commands. `docs/TESTING.md` has the details. Do not start Docker for this.

## 2. Frontend (from `frontend/`)

```
npm run build                                      # tsc --noEmit, then vite build
```

## 3. Browser gates (from `design/prototype/`)

Needs the API (`cd backend; .venv\Scripts\python -m app`) and Vite (`cd frontend; npm run dev`). On Git Bash prefix
each command with `MSYS_NO_PATHCONV=1`. `APP_URL` and `API_URL` override the default addresses
(http://127.0.0.1:5180 and http://127.0.0.1:8020).

| Script | Arguments | Side effects |
|---|---|---|
| `app-search.mjs` | `<outdir>` | none |
| `app-flows.mjs` | `<outdir>` | decisions made and undone |
| `app-a11y.mjs` | `<outdir>` | none |
| `app-e2e.mjs` | `<outdir> <cik>` | creates an investigation: archive it afterwards (`DELETE /api/investigations/<id>`) |
| `app-progress.mjs` | `<outdir> <investigation id>` | adds a run |
| `app-ai.mjs` | `<outdir> <finding id>` | one real AI call (quota) |
| `app-demo.mjs` | `<outdir> <inv normal> <inv difficult> <cik without 10-K>` | none |
| `app-shots.mjs` | `<outdir> <width> <path>=<name> ...` | none; fails on console errors or failed requests |

Check that the investigation and finding ids you pass still exist (`GET /api/investigations`).

## Rules

- Stop only processes this project started, matched by port and by a command line containing `-m app` or `vite`.
  Ports 8000 and 8010 belong to other applications: never touch them.
- A provider outage is a skip, never a pass. A flaky gate is rerun and both results are recorded.
