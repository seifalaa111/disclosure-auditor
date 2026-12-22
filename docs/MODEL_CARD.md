# Model card

What decides, what only assists, and where each part stops. Constants below were read from the code or from the loaded
models (not from memory); the counts come from the c8 evaluation data.

## Components and why each was chosen

| Component | Model or method | Role | Why this choice |
|---|---|---|---|
| Claim extraction | Rules: a lexicon of claim types (`backend/app/claims/lexicon.py`), a number parser (`backend/app/processing/numbers.py`), period and modality rules | Turns filing sentences into structured statements with figures, units, currency, period, scope and modality | Every figure must keep its exact character offsets and its unit, scale and period; rules make that auditable. A trained extractor would need labelled spans that do not exist for this task. |
| Retrieval (meaning) | `sentence-transformers/all-MiniLM-L6-v2`, a 6-layer bi-encoder (encoder only), 384-dimensional L2-normalised vectors | Finds the statements about a topic and the candidate counterpart of each statement in the other year | Thousands of statements per filing must be compared quickly on a CPU: a bi-encoder embeds each sentence once and compares by dot product. |
| Retrieval (words) | BM25 through SQLite FTS5 (PostgreSQL: full-text search) | Exact terms (instrument names, "commercial paper") the encoder can blur | Fused with the dense list by reciprocal rank fusion (k = 60). Measured against each alone in `docs/EVALUATION_REPORT.md`, section 5. |
| Contradiction signal | `cross-encoder/nli-deberta-v3-xsmall`, an encoder cross-encoder with an NLI head (entailment, neutral, contradiction) | One signal for text-only statements in the same period; never decides alone | Contradiction needs the two sentences read together, which a cross-encoder does; the head is used as trained (no new head), and its label order is read from the model's config at load time. |
| Decision | Deterministic classifier (`backend/app/engine/classifier.py`) | Category, reasons, numeric comparison | Similarity is not contradiction: figures are compared only after unit, scale, currency, period and scope agree, so results are reproducible and explainable. |
| Explanation (optional) | A hosted or local LLM (Gemini, Groq, OpenRouter, Mistral, Ollama, Anthropic), decoder only | Drafts a plain-language summary of a finding the engine already made | Generation is the only place a decoder helps; it is kept out of every decision because its output cannot be reproduced exactly. Off unless a key is configured. |

No model was fine-tuned or trained for this project. The pretrained models are used as published.

## Versions, limits and operating constraints

| Model | Revision used (local cache) | Weights on disk | Input limit (read from the loaded model) | Inputs over the limit in the evaluation data |
|---|---|---|---|---|
| all-MiniLM-L6-v2 | `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | 90.9 MB | `max_seq_length` 256 tokens | 0 of 5,044 statements (longest 239 tokens, 99th percentile 98) |
| nli-deberta-v3-xsmall | `a150876415327c80daeff35ca6f68f5ed8cf5c24` | 283.4 MB | `max_length` 512 tokens for a sentence pair | 0 of 205 labelled pairs (longest 412 tokens) |

- **Pinning**: the code loads the models by name (`EMBEDDING_MODEL`, `NLI_MODEL` settings), first from the local cache,
  and downloads them only if missing. It does not pin a revision, so a fresh machine gets the current revision on the
  Hugging Face Hub. The revisions above are the ones every reported number used. To reproduce exactly, download those
  revisions (for example `huggingface-cli download sentence-transformers/all-MiniLM-L6-v2 --revision 1110a243...`).
- **Long inputs**: a statement is at most 1,500 characters by rule. Longer passages are not embedded whole: the
  extractor works sentence by sentence, so no input is truncated in practice (table above). If one ever exceeded the
  limit, the library would truncate it silently; the numbers above show this did not happen.
- **Hardware**: CPU only. Processing one 10-K (parse, sections, claims, embeddings) takes 6.4 to 13.9 seconds on the
  development laptop; a run over three filings and one topic, 3.0 to 7.1 seconds.
- **LLM settings**: prompt version p2 (`backend/app/llm/prompts.py`); JSON constrained by a schema; at most 6,000
  input and 2,000 output tokens (an over-budget package is refused, never truncated); reasoning level "low"; provider
  default temperature (Ollama: 0); 45 second deadline across retries and the fallback provider. Measured latency:
  Gemini median 7.6 s, Groq median 0.7 s (`evaluation/results/llm_configs.md`). Cost on the free tiers used: 0.
- **Random seeds**: nothing in the decision path is random. The blind sheets are shuffled with a fixed seed (20261222).
  Hosted LLMs offer no seed for these models, which is one more reason they make no decision.

## Coverage, bias and known limits

- **Language**: English only. A non-English sentence produces no claim (tested in
  `backend/tests/unit/test_robustness.py`), so a filing in another language would produce no findings rather than
  wrong ones.
- **Document type**: US 10-K annual reports with inline XBRL. Foreign private issuers (20-F, 40-F) cannot be
  investigated, and the application says so (`docs/DEMO.md`, part 3).
- **What the evidence covers**: three large US consumer companies, two topics (debt; capital returns for Costco), fiscal
  2023 to 2026. The other ten topics, smaller filers, banks and insurers (whose debt language differs) are not
  evaluated. The lexicon was extended from these filings, so it is biased toward their wording.
- **Figures written under "in millions"** are stored as written (Costco's "$953" is 953): comparisons are unaffected,
  absolute values are shown as in the filing (`docs/EVALUATION_REPORT.md`, section 7).
- **Recall**: the engine misses changes a figure diff would catch (held-out change recall 0.68 Costco, 0.33 Target) and
  clears some statements as "found elsewhere" when their counterpart changed. Section 8 of the evaluation report lists
  the failure types with item IDs.
- **Contradictions on real data**: none occurred in the labelled real pairs, so real-data precision for the
  contradiction and numerical-inconsistency classes is unknown.
- **The embedding model's bias**: it was trained mostly on web and question-answer text, not filings; it rates
  sentences about similar instruments as close even when they concern different facilities. Alignment therefore needs
  subject, instrument and period agreement on top of the vector score.

## When the system abstains

The engine prefers no answer to a wrong one, and says which:

| Situation | What the analyst sees |
|---|---|
| Another statement matches almost as well (ambiguous alignment) | Insufficient evidence, with the reason |
| Units, currency, scale, period type, scope or basis differ | Not comparable (hidden by default), with the mismatch named |
| One side has no figure, or the period cannot be resolved | No numeric conclusion; text signals only |
| A statement has no counterpart in the other filing | Candidate omission or new disclosure, with the closest statement shown as context |
| Retrieval finds nothing above the relevance floor | Nothing is compared; an empty topic gives an insufficient-evidence result |
| Evidence quote does not re-slice from the filing at its offsets | The finding is dropped |
| AI provider unavailable, over budget, or its answer fails validation | Status shown (unavailable, skipped, failed, rejected); the rules-based explanation stays; nothing is generated in its place |
| Fewer than two 10-K reports in the chosen years | The investigation is refused with the reason |

Findings stay "unreviewed" until an analyst decides; nothing is published or acted on automatically.

## Rebuilding models and indexes

1. **Models**: they download on first use into the Hugging Face cache (`~/.cache/huggingface/hub`). To prepare an
   offline machine, run once with network access, or download the revisions above.
2. **Indexes**: embeddings and full-text rows are built when a filing is processed. To rebuild from nothing: delete the
   database (default `data/auditor.db` at the project root, or point `DATABASE_URL` at an empty database), run
   `python -m alembic upgrade head` from `backend/`, start the API, then fetch and process the filings from the UI (Companies, Fetch
   filing index, New investigation, Fetch and process) or through `POST /api/companies/{cik}/refresh` and
   `POST /api/filings/ingest`.
3. **After an extractor change**: bumping `EXTRACTOR_VERSION` makes every processed filing stale; the worker re-queues
   them at start (`backend/app/jobs/upgrade.py`). Older claims stay in the database because earlier findings cite them.
