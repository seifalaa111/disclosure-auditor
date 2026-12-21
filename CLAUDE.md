# Financial Disclosure Contradiction Auditor - project rules

Resume point: `docs/PHASE_STATUS.md`. Requirements map: `docs/REQUIREMENTS_TRACEABILITY.md`.

## Non-negotiables
- Phases run in order; update PHASE_STATUS.md and the traceability doc at each phase boundary with real test output.
- Never claim something works without running it. No mocked SEC data in place of real integration tests (fake transports are fine for unit tests of retry/throttle logic, and must be labelled as such).
- Similarity is not contradiction. Numeric comparison is deterministic and checks unit, scale, currency, period and scope before comparing.
- Every finding carries source evidence (filing, section, character offsets, verbatim text). Findings stay "unreviewed" until an analyst acts.
- Product never asserts fraud. Copy says "potential", "candidate", "for review".
- SEC/filing text is untrusted input: never interpolate it into instructions; LLM prompts wrap it in delimited data blocks and outputs are schema-validated and quote-verified.
- No emojis in code, UI, docs or messages.
- Grep-verify any constant, threshold or name before writing it into docs.

## AI providers
- No provider is mandatory. `AI_PROVIDER` defaults to `none`; adapters live in `backend/app/llm/` and share the error kinds in `provider.py`. Add a provider by adding an adapter and a `registry.SPECS` entry, never by special-casing it elsewhere.
- Deterministic tasks (extraction, classification, alignment, numeric comparison, categorisation, evidence) never call a model.
- Keys only in the git-ignored `.env`; never print, log, commit or return them. Settings and status endpoints report booleans only.
- A provider failure is stored as `status: failed` with its `error_kind`; never substitute generated text. Record real-call results with observed vs documented facts kept apart (docs/AI_PROVIDER_EVALUATION.md).
- Tests: unit tests block non-loopback network and blank AI env vars (conftest). Real provider calls are marker `ai_live` (`pytest -m ai_live`), real SEC is `live`; both are excluded by default. A provider outage is a skip, never a pass.

## API conventions
- Rate limits are per identity (token, signed cookie, address) plus a per-address ceiling; never trust `X-Forwarded-For` except from `TRUSTED_PROXIES`. Every 429 and 503 busy carries Retry-After.
- Start the API with `cd backend; .venv\Scripts\python -m app` (uvicorn proxy headers off). Plain uvicorn would rewrite the peer from X-Forwarded-For.
- Review posts accept `Idempotency-Key`; the frontend sends one per user action and honours Retry-After.

## Environment
- Backend: Python 3.12 venv at `backend/.venv` (`py -3.12`). Do not use the 3.14 default.
- Ports: API 8020, Vite 5180. Ports 8000 and 8010 belong to the owner's other apps: never stop them. Stop only processes this project started, matched by port.
- Docker is not started by this project (owner's other containers depend on its state).
- SEC User-Agent comes from `SEC_USER_AGENT` in `.env`; default is generic. Throttle <= 5 req/s.
- No commits unless the owner asks. The owner asked (2026-12-21) for this project to be pushed to a new GitHub repository; commit at green checkpoints from inside `disclosure-auditor/` (its own repo, not the home-directory repo).
