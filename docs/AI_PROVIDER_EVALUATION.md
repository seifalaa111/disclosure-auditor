# AI provider evaluation

Date: 2026-12-21. Scope: which AI provider the application uses for its optional, advisory explanations, and how
the application stays independent of any one vendor.

Each fact below is marked by its source:
- **[doc]**: read from the provider's official documentation on 2026-12-21.
- **[observed]**: seen in a real API call from this machine on 2026-12-21.
- **[unverified]**: not confirmed; treat as unknown.

## 1. What the AI does in this product (and what it does not)

The contradiction engine is deterministic. These steps never call a model, so the output is reproducible and
fingerprints (and therefore carried-over analyst decisions) stay stable from run to run:
- claim extraction;
- claim classification;
- cross-year alignment;
- numeric comparison (units, scale, currency, period, scope);
- temporal relation;
- categorisation;
- evidence verification.

The model layer does one thing: it drafts an advisory explanation for a finding the engine already produced. The
draft is stored beside the rules-based explanation and is kept only if all of the following hold:
1. It parses as the requested JSON schema.
2. Every quote is found verbatim in the evidence block it names.
3. It contains no accusation that the evidence itself does not contain, and never asserts misconduct.

It cannot change a finding's category, evidence or review status. The task map is exposed at `GET /api/ai/status`
(`tasks`):

| Task | Done by | Why |
|---|---|---|
| Claim extraction, claim classification | Deterministic rules | More than 300 claims per 10-K. Free daily quotas are 50 to 100 requests per model, and non-deterministic output would change fingerprints between runs. |
| Alignment, numeric comparison, categorisation | Deterministic code | Correctness must be checkable; numbers are compared with unit, scale, period and scope rules. |
| Evidence validation | Deterministic | Quotes are checked verbatim against stored filing text. |
| Explain potential contradiction / numerical inconsistency | "strong" model tier | Needs the most careful reading. |
| Explain other categories | "cheap" model tier | Short descriptive summaries. |

What is sent:
- the engine's own record of the finding (category, title, explanation, reasons, numeric comparison);
- the verified filing passages, which are public SEC text.

Analyst notes, review history and any personal data are never sent (`build_package` in `backend/app/llm/explain.py`).

## 2. Providers evaluated

### Google Gemini (AI Studio API key)
- **Free tier [doc]:** the pricing page lists these models as free of charge for input and output:
  - `gemini-3.8-flash`
  - `gemini-3.6-flash`
  - `gemini-helium`
  - `gemini-4-hydrogen`
  - `gemini-3.5-flash-lite`, plus other Flash-Lite models
- **Free-tier limits [unverified]:** per-model RPM, TPM and RPD for these text models are not stated on the
  rate-limits page. That page says limits vary by model and are shown in AI Studio. Limits apply per project, and
  requests per day reset at midnight Pacific time [doc].
- **Context [observed]** (models list API): `gemini-3.5-flash-lite` and `gemini-helium` have a 1,048,576-token input
  limit and a 65,536-token output limit.
- **Structured output [observed]:** `generateContent` with `generationConfig.responseMimeType: "application/json"` and
  `responseJsonSchema` returned schema-valid JSON on both models. Google's documentation now points to a newer
  "Interactions API"; `generateContent` still works but could be retired later [doc + observed].
- **Thinking [observed]:** `gemini-helium` used 351 thinking tokens on a one-line prompt when no thinking level was set.
  `thinkingConfig.thinkingLevel` values `low` and `minimal` are accepted by both models. The adapter sends `low` by
  default (`AI_REASONING`).
- **Latency [observed]:**
  - `gemini-3.5-flash-lite`: 0.7 to 1.5 s.
  - `gemini-helium`: 2.8 to 17.9 s.
  - On a real explanation package (about 520 input tokens), flash-lite took 1.2 to 1.5 s.
- **Reliability [observed]:** this is the main weakness.
  - `gemini-3.8-flash` and `gemini-3.6-flash` returned `503 UNAVAILABLE` ("high demand") on every attempt.
  - `gemini-helium` returned 503 or hung until the timeout in two of five strong-tier attempts.
  - One connection was dropped without a response (`RemoteProtocolError`).
  - `gemini-3.5-flash-lite` failed none of its calls.
- **Errors [observed]:**
  - invalid key: HTTP 400 `INVALID_ARGUMENT` with reason `API_KEY_INVALID`, not 401;
  - retired model: HTTP 404 `NOT_FOUND` (`gemini-2.5-flash-lite` "is no longer available to new users");
  - overload: 503 `UNAVAILABLE`.
  - Limits return 429 `RESOURCE_EXHAUSTED` [doc]. The day-versus-minute distinction is read from the error details
    (QuotaFailure `quotaId`, RetryInfo `retryDelay`) [doc shape; not observed, no quota was exhausted].
- **Token usage [observed]:** `usageMetadata.promptTokenCount`, `candidatesTokenCount`, `thoughtsTokenCount`.
- **Data use [doc]:**
  - On the free (unpaid) tier, Google may use prompts and responses to improve its products, and human reviewers may
    read them. Google advises against sending sensitive or confidential information.
  - The paid tier does not use prompts for product improvement.
  - Apps served to users in the EEA, Switzerland or the UK must use paid services.
  - Users must be 18 or older.
  - Professional and business use is the stated purpose.
- **Lifecycle [doc]:**
  - Stable model names rarely change.
  - Preview models are deprecated with at least 2 weeks' notice.
  - `-latest` aliases change with 2 weeks' notice.
  - Experimental models can change at any time.
- **Paid prices [doc]**, USD per 1M tokens in / out:

  | Model | Input | Output |
  |---|---|---|
  | `gemini-helium` | 1.50 | 7.50 |
  | `gemini-3.8-flash` | 0.75 (1.50 from 2027-01-01) | 3.75 (7.50 from 2027-01-01) |
  | `gemini-3.5-flash-lite` | 0.30 | 2.50 |

### Groq
- **Free plan [observed]**, from response headers on `openai/gpt-oss-120b` and `-20b`:
  - `x-ratelimit-limit-requests: 100`, which is requests per day per Groq's documentation [doc];
  - `x-ratelimit-limit-tokens: 8000`, which is tokens per minute [doc].

  In practice that is about 100 explanations a day and a few a minute.
- **Models [observed]:**
  - `openai/gpt-oss-120b` and `openai/gpt-oss-20b`: 131,072 context and 65,536 max completion.
  - `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` were shut down on 2026-08-16 [doc] and are no longer listed
    [observed].
- **Structured output [observed]:** strict `json_schema` works on both gpt-oss models. Strict mode requires every
  property to be required and `additionalProperties: false` [doc]; the product schema already meets that.
- **Latency [observed]:** 0.45 to 0.5 s on the probe and 2.0 s on a real explanation package.
- **Errors [observed]:**
  - invalid key: 401 `invalid_api_key`;
  - rate limits: 429 with `retry-after` [doc];
  - a schema miss in best-effort mode: 400 "Generated JSON does not match the expected schema" [doc].
- **Data [doc]:** no retention of inference inputs by default. Data may be logged for up to 30 days only for
  reliability or abuse investigations. Zero data retention is available.
- **Lifecycle [doc]:**
  - Production models get a shutdown date and a replacement.
  - Preview models can be removed at short notice.
  - Recent notice periods ranged from about 3 weeks to 2.5 months.

### OpenRouter
- **Free tier [doc]:** `:free` model variants are limited to:
  - 20 requests per minute and 50 per day while less than $10 of credits has ever been bought;
  - 1,000 per day after that.

  A negative balance can cause 402 errors even on free models.
- **Free models with structured output [observed]**, from the public `GET /api/v1/models` list, which needs no key:
  - `z-ai/glm-5.3:free`
  - `nvidia/nemotron-3.5-super-vl:free`
  - `prime-intellect/intellect-4:free`
  - `liquid/lfm-3-1.7b:free`
  - `~z-ai/glm-latest:free`
- **Structured output [doc]:** `response_format.json_schema` with `strict`. The adapter sets
  `provider.require_parameters: true` so requests only go to endpoints that honour it. Enforcement still "varies by
  provider" [doc].
- **Data [doc]:** retention and training depend on the upstream provider. There are separate account settings for
  free and paid models, and an opt-out from providers that train on data.
- **Not verified live:** there is no OpenRouter key. The adapter's request shape and error handling are tested with a
  fake transport only.

### Mistral
- **[observed]** The available key authenticates (the models list returns 200). Every generation request returned
  HTTP 402 `billing_no_api_budget_configured` ("You need a subscription to access this API").
- **[unverified]** Free-plan terms, limits and data use: the documentation site timed out on every attempt on
  2026-12-21.
- **Status:** the adapter is built. The billing-error path is verified live; generation is BLOCKED until the key has a
  plan.

### Ollama (local)
- **[doc]** `POST /api/chat` with `format` set to a JSON schema and `stream: false`. Token counts come back as
  `prompt_eval_count` and `eval_count`. Everything runs on the local machine.
- **Not verified live:** Ollama is not installed on the development machine. Installing it and downloading a model
  was not done (several GB), so the adapter is tested with a fake transport only.

### Anthropic (optional)
- Kept as an optional adapter using the official SDK, which is imported lazily. The application runs without the
  `anthropic` package or a key. It is paid, there are no credentials here, and it is not verified live.

## 3. Selection

| Role | Provider | Models (strong / cheap) | Why |
|---|---|---|---|
| Primary | Gemini | strong `gemini-helium`, `gemini-3.8-flash`, then `gemini-3.5-flash-lite`; cheap `gemini-3.5-flash-lite`, `gemini-flash-lite-latest` | Free tier, 1M context, schema-constrained JSON verified live, fastest cheap tier observed. |
| Fallback (`AI_FALLBACK_PROVIDER=groq`) | Groq | `openai/gpt-oss-120b` / `openai/gpt-oss-20b` | Strict JSON verified live and the most reliable responses observed, but a small daily quota (100). |
| Additional | OpenRouter | `z-ai/glm-5.3:free` / `nvidia/nemotron-3.5-super-vl:free` | Free models with structured output; low daily quota without credits. Not verified. |
| Local | Ollama | `llama3.1:8b` (configure) | No data leaves the machine. Not verified. |
| Optional | Mistral, Anthropic | provider defaults | Paid or plan-gated. |

**Why Gemini is the primary.** It offers free access with structured output and a large context. Its cheap model was
both the fastest and the most reliable model observed.

**Why the strong chain ends with the cheap model.** On the evaluation day the strong Gemini models were often
overloaded. A verified explanation from the cheaper model is better than none.

**Why Groq is the fallback.** Groq answered every call quickly, but its 100-requests-per-day free limit makes it a
poor primary.

**Why the default is on demand.** Automatic explanation after every run (`AI_AUTO_EXPLAIN`) is off by default. With
free quotas of 50 to 100 requests a day, explaining on demand, with the cache, keeps quota for the findings an
analyst actually opens.

**Before production use with confidential material:**
- Use a paid Gemini tier, Groq with zero data retention, or Ollama.
- Free Gemini lets Google use inputs. This application sends only public SEC text and engine output, but an operator
  should still make this choice deliberately.
- The Gemini key on this machine comes from another local project, so the two share its quota. Whether it is on the
  free or a paid tier is not confirmed [unverified].

## 4. How the application stays provider-independent

- `backend/app/llm/provider.py` defines the contract every adapter returns:
  - `complete_json(model, system, user, schema, limits)` returns a `CallResult`;
  - `CallResult` carries text, tokens, latency, request id and an `error_kind`.
- The error kinds are: auth, billing, quota, rate_limited, unavailable, timeout, network, model_not_found,
  bad_request, refusal, truncated, malformed and not_configured. The explain layer decides whether to retry, try the
  next model, switch provider or stop using only these kinds, never a provider-specific code.
- Adapters:
  - `gemini_provider.py` (REST `generateContent`);
  - `openai_compat_provider.py` (Groq, OpenRouter, Mistral);
  - `ollama_provider.py`;
  - `anthropic_provider.py` (official SDK).

  All REST adapters use `httpx`, which was already a dependency, so no vendor SDK is required.
- `registry.py` holds:
  - default model chains per provider and tier;
  - which model IDs belong to which provider, so a stored Claude model is never sent to Gemini, and a broad pattern
    such as Groq's rejects other vendors' families;
  - credential lookup;
  - a no-network availability check;
  - the in-process last-call status used by `/api/health` and `/api/ai/status`.
- **Retries** (`http_provider.py`):
  - retryable kinds are retried at most `LLM_MAX_RETRIES` (2) times;
  - `Retry-After` or Gemini's `retryDelay` is honoured when it is at most `LLM_MAX_RETRY_WAIT_S` (20 s);
  - each request times out after `LLM_TIMEOUT_S` (25 s);
  - one explanation never takes longer than `AI_DEADLINE_S` (45 s) across retries, fallback models and the fallback
    provider. The primary gets 60% of that when a fallback is configured.
- **Quota protection:**
  - `explain_run` stops at the first auth, billing, quota or not-configured result;
  - the API applies a stricter per-identity bucket to `/explain` (burst 6, refill 0.2 per second);
  - `LLM_MAX_CALLS_PER_RUN` (25) caps automatic runs.
- **Caching:**
  - An `ok` explanation is reused for a later run's finding with the same fingerprint only when a SHA-256 of all of
    these matches: provider, model chain, prompt version, extractor version, pipeline version, reasoning setting,
    output limit and the complete evidence package.
  - Any change to the filing text, the processing version, the prompt or the model makes it stale, and it is not
    reused.
  - `POST /api/findings/{id}/explain?refresh=true` bypasses the cache.
- **Failure visibility:**
  - A missing key or provider gives 503 with the reason, and no call is made.
  - A provider failure is stored on the finding as `status: failed` with its `error_kind`.
  - `GET /api/ai/status` reports availability, the last call's outcome and degraded states for the UI.
  - Nothing is ever fabricated: the rules-based explanation always stands.
- **Cost:** `AI_BILLING=free` (the default) records cost 0 and still counts tokens. With `paid`, cost is estimated from
  the prices above, and is None, not a guess, for an unlisted model.

## 5. Verification record

| Check | Mocked (unit) | Real API |
|---|---|---|
| Gemini request shape, JSON schema, usage, thought parts skipped | yes (`tests/unit/test_ai_providers.py`) | PASS: explanation validated (`test_real_explanation_passes_validation[gemini-material_change]`) |
| Gemini strong tier | yes | Intermittent: 3 of 5 real strong-tier calls succeeded (`gemini-helium`); 2 failed with 503 or a request timeout and were reported as skipped, not counted as passes |
| Gemini invalid key gives auth | yes (captured body) | PASS |
| Gemini overload, retired model | yes (captured bodies) | observed directly (503, 404) |
| Gemini daily quota vs minute limit | yes (documented shape) | not observed |
| Groq strict JSON explanation, both tiers | yes | PASS |
| Groq invalid key gives auth | yes (captured body) | PASS |
| Mistral 402 gives billing | yes (captured body) | PASS (generation BLOCKED: no plan) |
| OpenRouter | yes | BLOCKED: no key |
| Ollama | yes | BLOCKED: not installed |
| Anthropic | yes (fake SDK client) | BLOCKED: no credentials |
| Real Apple finding through `POST /api/findings/{id}/explain` (Gemini) | n/a | PASS: `ok` from `gemini-3.5-flash-lite`, quotes verbatim, category and status unchanged, asking again returned the stored result without a second call |
| Gemini with Groq fallback, strong tier | yes (fallback used after overload, never after a bad key) | PASS: Gemini served within the limit |
| Real cross-provider switch | yes | PASS: a missing Gemini model (404, model_not_found) switched to Groq `openai/gpt-oss-120b`, status ok (`test_real_switch_to_groq_when_gemini_model_is_missing`). A switch caused by a real overload has not been observed |

Command for the real checks (keys read from the project `.env`):

```
cd backend
AUDITOR_TEST_CACHE=../data/testcache .venv/Scripts/python -m pytest -m ai_live tests/integration/test_ai_live.py -v -s
```
