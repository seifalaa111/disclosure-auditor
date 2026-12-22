# NLP project requirements: check against the delivered system

Every bullet of the course's "NLP / Generative AI Project" requirements (five pages), with where it is met and how
well. Status: **Met**, **Met, with limits** (done, with a stated weakness), **Partly** (part of it is missing or was
done out of the required order).

Chosen approach (architecture selection rule): **RAG** as the primary approach (retrieval over SEC filings, every output
grounded in cited passages), with **Transformers** as the complementary approach (a MiniLM bi-encoder for retrieval and
alignment, a DeBERTa NLI cross-encoder as a contradiction signal). An **LLM application** (optional explanations with
structured output) is a third, optional layer. The flow required by the rule is:
baseline (`evaluation/baselines.py`) → chosen technique (hybrid retrieval and the deterministic engine) → controlled
comparison (`docs/EVALUATION_REPORT.md`, sections 4 to 6) → final application (`frontend/` on `backend/`).

Project contract, in this system: SEC filing (input) → sections, claims, hybrid retrieval, alignment, deterministic
classification (NLP processing) → ranked candidate findings (useful output) → verbatim quotes with offsets, reasons and
checks (evidence) → insufficient evidence, not comparable, or refusal with a reason (fallback when uncertain).

## 01 Problem definition and scope

| Requirement | Status | Evidence |
|---|---|---|
| Real-world use case, intended users, decision or workflow supported | Met | `docs/PRODUCT_DISCOVERY.md` sections 1 to 5: disclosure analysts comparing a company's 10-K reports across years; workflow from company search to a reviewed, exported finding. |
| Primary task stated | Met | Pair classification of statements from two filings (extraction and retrieval feed it); `docs/EVALUATION_REPORT.md` section 1. |
| Example inputs, expected outputs, response format | Met | Input: company, topic, fiscal years (`POST /api/investigations`, `docs/TECHNICAL_ARCHITECTURE.md` section 5). Output: findings with category, reasons, numeric comparison and evidence (`GET /api/findings/{id}`); worked examples in `docs/DEMO.md`. |
| Measurable success criteria; correct, unsupported and unsafe responses | Met | `docs/PRODUCT_DISCOVERY.md` section 12 (written in Phase 1); per-class precision, recall, F1 and surfacing precision in the evaluation report. Correct: a category matching the label with verified evidence. Unsupported: a finding without evidence that re-slices from the filing (dropped). Unsafe: any assertion of misconduct (rejected, `backend/app/llm/explain.py`). |
| System boundary, limitations, why this approach | Met | `docs/SOLUTION_DESIGN.md` sections 9 and 10, `docs/MODEL_CARD.md` ("Components and why each was chosen", "Coverage, bias and known limits"), `docs/PRODUCT_DISCOVERY.md` section 10 (non-goals). |

## 02 Dataset and evidence foundation

| Requirement | Status | Evidence |
|---|---|---|
| Sources, permissions, languages, domain, collection method | Met | `docs/DATASET_CARD.md`, "Sources". |
| Profile: size, label quality, text lengths, duplicates, missing records, class or topic coverage | Met | `evaluation/profile_dataset.py`, `evaluation/results/dataset_profile.md`, summarised in `docs/DATASET_CARD.md`. |
| Privacy, sensitive content, copyright, benchmark contamination | Met | `docs/DATASET_CARD.md`, "Privacy, sensitive content, copyright" and "Contamination". |
| Independent evaluation cases reserved before model selection; no document or entity overlap | Met, with limits | Models were chosen in Phase 3 and never trained or tuned on labels. Each company was labelled blind and committed before its predictions were opened (Costco e0feafd, Target 4fefb50, Starbucks 910dbb1). Three different companies: no shared filings or entities. Limit: after each held-out scoring, fixes were made on that set, so all three are now development sets; held-out numbers are reported separately. |
| Source IDs, document versions, labels and metadata kept | Met | Accession numbers, document ids, section codes and character offsets on every claim, evidence quote and label (`evaluation/real/*/sheet.jsonl`); pipeline and extractor versions on every claim; the engine commit of every result. |

## 03 Text processing and representation

| Requirement | Status | Evidence |
|---|---|---|
| Domain-aware normalisation, language detection or segmentation | Met | `backend/app/processing/html.py` (inline XBRL, hidden elements, running headers, whitespace including no-break and zero-width spaces), 10-K item detection (`sections.py`), sentence segmentation and "in millions" style numbers (`numbers.py`). Language: English only by design; non-English text produces no claim (`test_robustness.py`). |
| Tokenizer and representation chosen | Met | Statement-level chunks (one claim per sentence) embedded by MiniLM's WordPiece tokenizer into 384-dimensional vectors, plus BM25 terms; `docs/MODEL_CARD.md`. |
| Long inputs, noisy text, multilingual content | Met | Long inputs: 0 of 5,044 statements over the 256-token limit, 0 of 205 pairs over 512 (`docs/MODEL_CARD.md`). Noisy text: HTML tables, footnote markers, invisible characters (`test_robustness.py::test_invisible_characters_in_a_figure_do_not_change_its_value`). Multilingual: out of scope, refused rather than misread. |
| Consistent preprocessing; transformations and exclusions documented | Met | No training step; the evaluation scores the product's own runs, so the same code path produces both. Exclusions: headings and fragments (c8 rule), sentences outside the topic's sections, statements over 1,500 characters (`backend/app/claims/extractor.py`); the candidate filter is documented in `docs/SOLUTION_DESIGN.md` section 5. |
| Alignment between raw text, labels, spans and sources | Met | 1,407 of 1,407 stored figures equal the document text at their offsets; every evidence quote re-read at its offsets matches (`evaluation/results/*_pipeline.md`); labels are keyed by accession and offsets. |

## 04 System design and baselines

| Requirement | Status | Evidence |
|---|---|---|
| Component flow diagram | Met | `docs/SOLUTION_DESIGN.md` section 11 (eight diagrams), `docs/TECHNICAL_ARCHITECTURE.md`, and the explainer page (`docs/explainer/index.html`). |
| Pretrained models or services chosen deliberately; versions, context limits, constraints | Met, with limits | `docs/MODEL_CARD.md`. Limit: model revisions are recorded but not pinned in code. |
| Meaningful baseline before the advanced technique | Partly | Four pair baselines, an exact-match one-sided baseline, and keyword-only and meaning-only retrieval are built and scored on the same items (`evaluation/baselines.py`, `evaluation/retrieval_pool.py`). They were built after the engine, not before; the report says so. |
| Prompts, generation settings, seeds fixed; configurations recorded | Met, with limits | Prompt version p2, schema-constrained output, settings per adapter (`docs/EVALUATION_REPORT.md` section 6); every run stores its configuration snapshot; sheet shuffles use seed 20261222; the decision path has no randomness. Limit: hosted LLMs offer no seed. |
| Purpose of each component; no layers without measurable benefit | Met, with limits | `docs/EVALUATION_REPORT.md` section 10 gives each layer's measured benefit and a decision. NLI shows no benefit on real data and is kept as a switchable option for the reason given there. |

## Implementation requirements of the chosen approaches

### RAG

| Requirement | Status | Evidence |
|---|---|---|
| Traceable documents and source metadata | Met | Accession, form, filing date, period, document, section and offsets on every passage; *SEC source* link on every quote. |
| Chunk, embed and index searchable content | Met | Sentence-level claims, MiniLM embeddings stored per claim, FTS5 or PostgreSQL full-text index (`backend/app/retrieval/`). |
| Answers with verifiable source citations | Met | Every finding's evidence is re-verified against the filing at its offsets before it is stored; unverifiable evidence drops the finding. |
| Missing or weak retrieval evidence | Met | Dense relevance floor (`DENSE_FLOOR` 0.30), ambiguous alignment gives insufficient evidence, no counterpart gives a candidate omission with the closest statement as context, an empty topic gives insufficient evidence (`docs/MODEL_CARD.md`, "When the system abstains"). |

### Transformers

| Requirement | Status | Evidence |
|---|---|---|
| Encoder, decoder or seq2seq choice justified | Met | Encoder bi-encoder for retrieval, encoder cross-encoder for NLI, decoder only for optional explanations (`docs/MODEL_CARD.md`). |
| Tokenisation and inference pipeline | Met | `backend/app/retrieval/embeddings.py`, `backend/app/engine/semantic.py`: lazy loading, local cache first, batched CPU inference, label order read from the model config. |
| Adapt model or head if needed | Met | Not needed: both models are used as published, with their own heads; the decision is made by rules on top. |
| Compared to a simpler task-specific baseline | Met, with limits | `docs/EVALUATION_REPORT.md` section 4: the figure-diff baseline beats the held-out engine's accuracy on two of three sets; the engine has the higher precision. Reported as measured. |

### LLM application (optional layer)

| Requirement | Status | Evidence |
|---|---|---|
| Local or hosted LLM selected responsibly | Met | Off unless configured; keys only in the git-ignored `.env`; local Ollama supported; free tiers; `docs/AI_PROVIDER_EVALUATION.md`. |
| Prompt and expected output format defined | Met | `backend/app/llm/prompts.py`: system rules, engine record as JSON, filing text in nonce-tagged data blocks, JSON schema output. |
| Outputs validated, uncertainty handled | Met | Schema, verbatim quotes, accusatory-language check; failures stored as failed, rejected, skipped or unavailable, never replaced by generated text. |
| Prompt or model configurations compared | Met, with limits | Gemini flash-lite against Groq gpt-oss-20b on the same 8 findings (`docs/EVALUATION_REPORT.md` section 6). Small sample, stated. |

## 05 Evaluation and comparative evidence

| Requirement | Status | Evidence |
|---|---|---|
| Representative held-out set with documented reference answers | Met, with limits | 205 labelled pairs and 80 one-sided items over three companies, labelled by `evaluation/LABEL_GUIDE.md`. Limits: one annotator; two topics; no real contradiction occurred. |
| Selected system against its baseline, same cases and process | Met | `evaluation/baselines.py` and `evaluation/retrieval_pool.py`, scored as `score_pairs.py` scores the engine. |
| Task-specific metrics; quantitative results and qualitative examples | Met | Per-class precision, recall and F1, surfacing precision and recall, absent precision and recall, P@K, pooled recall@20, nDCG@20; worked examples in the evaluation report section 8 and `docs/DEMO.md`. |
| Error analysis: failure types, weak inputs, sensitivity | Met | `docs/EVALUATION_REPORT.md` section 8; every wrong item in `evaluation/results/errors.md` (`evaluation/list_errors.py`); threshold sweep; extractor versions c4 to c8. |
| Latency, resource use or cost | Met | Processing 6.4 to 13.9 s per filing, runs 3.0 to 7.1 s, model sizes, LLM latency and tokens, cost 0 on free tiers (`docs/DATASET_CARD.md`, `docs/MODEL_CARD.md`, `evaluation/results/llm_configs.md`). |

## 06 Reliability, safety and limitations

| Requirement | Status | Evidence |
|---|---|---|
| Grounding, unsupported claims, hallucinations in generated output | Met | Every LLM quote must occur verbatim in its evidence block; 15 of 16 answers in the comparison passed and the one that asserted wrongdoing was rejected (`evaluation/results/llm_configs.md`). Engine output is not generated: its quotes are re-sliced from the filing. |
| Ambiguous, incomplete, out-of-domain and adversarial inputs tested | Met | `backend/tests/unit/test_robustness.py` (10 tests across the four kinds), plus `test_edge_cases.py`, `test_llm.py`, `test_api.py`; 196 tests pass on SQLite and PostgreSQL. |
| Private data protected; prompt injection and untrusted content guarded | Met | Keys never leave the server (settings report booleans only); filing text is data in delimited blocks with forged tags neutralised; injected instructions are flagged and cannot change a decision or produce an accepted accusation (`test_robustness.py`, `test_llm.py`). |
| Least-privilege tools; human confirmation for consequential operations | Met | The system only reads SEC EDGAR; the LLM has no tools and cannot change a finding; findings stay unreviewed until an analyst decides; archiving an investigation asks for confirmation and keeps every finding and decision. The owner chose not to harden further for this university deployment (pending dependency advisories are recorded in `docs/FINAL_TECHNICAL_AUDIT.md`). |
| Model bias, language coverage, limitations, when to abstain | Met | `docs/MODEL_CARD.md`, "Coverage, bias and known limits" and "When the system abstains". |

## 07 Web application

| Requirement | Status | Evidence |
|---|---|---|
| Functional web UI | Met | React 19 and Vite in `frontend/`: company search, filing library, investigations, findings with evidence, review queue, settings. |
| Interface connected to the NLP pipeline through a backend | Met | FastAPI in `backend/`, REST under `/api`, OpenAPI at `/api/docs`; browser scripts in `design/prototype/` drive the real app against the real API and SEC EDGAR. |
| Inputs validated; clear outputs, errors and safe fallback | Met | Request validation with a uniform error shape; UI error panels with retry and Retry-After countdown; empty states that say what is missing (`docs/DEMO.md`, part 3). |
| Citations, evidence or confidence only where justified | Met | Evidence on every finding; a signal level only where the engine has one; AI text labelled advisory. |
| Deployment link, app build or reproducible local demo | Met | Reproducible local demo: README run steps and `docs/DEMO.md` with its scripted run. |

## 08 Documentation and final submission

| Requirement | Status | Evidence |
|---|---|---|
| Organised source code, README, environment file, run instructions | Met | `README.md`, `.env.example`, `backend/`, `frontend/`, `evaluation/`, `docs/`. |
| Dataset origin, preprocessing, model choices, architecture, configuration | Met | `docs/DATASET_CARD.md`, `docs/MODEL_CARD.md`, `docs/SOLUTION_DESIGN.md`, `docs/TECHNICAL_ARCHITECTURE.md`. |
| Baseline comparison, evaluation protocol, metrics, error analysis | Met | `docs/EVALUATION_REPORT.md`, `evaluation/README.md`. |
| Model weights or safe retrieval and index rebuild steps | Met | `docs/MODEL_CARD.md`, "Rebuilding models and indexes" (weights are public on the Hugging Face Hub, revisions recorded). |
| Live demo: normal use, a difficult case, graceful failure | Met | `docs/DEMO.md`, backed by `design/prototype/app-demo.mjs` (ALL PASS) and its screenshots in `docs/demo/`. |

## Project acceptance check

| Item | Status | Evidence |
|---|---|---|
| Clear use case | Met | Problem and users defined (`docs/PRODUCT_DISCOVERY.md`). |
| Working pipeline | Met | Hybrid retrieval and the engine run end to end on real filings from the UI (`design/prototype/app-e2e.mjs`). |
| Evidence of quality | Met, with limits | Baselines and a blind held-out evaluation; the baseline comparison is mixed and reported as such. |
| Reliable behaviour | Met | Failure cases demonstrated (`docs/DEMO.md` part 3) and tested (`test_robustness.py`). |
| Usable application | Met | The web demo launches locally with two commands (README). |
