# Solution Design

Phase 2 deliverable. Logical design first; technology choices are confirmed in `TECHNICAL_ARCHITECTURE.md` (Phase 4).

## 1. Design summary

Two evidence tracks feed one comparison engine:

1. **Structured numeric track (deterministic).** SEC XBRL company facts give every reported value with its concept, unit, start/end dates and the accession that reported it. Same-period values reported by different filings are compared for restatement or recast; consecutive-period values are compared for material changes. No language model is involved.
2. **Text claim track (NLP + retrieval).** Filing HTML is segmented into Items, sentences become structured claims (type, modality, numbers, temporal reference, scope), claims are indexed for hybrid retrieval, aligned across fiscal years, then compared with deterministic rules plus a local natural-language-inference (NLI) signal.

Both tracks produce candidates in six categories. Every candidate passes evidence verification before it is stored, and stays unreviewed until an analyst acts. An optional LLM writes explanations for already-verified candidates only.

## 2. End-to-end flow

| # | Step | Input | Output | Processing logic | Component | Possible failures | Validation |
|---|---|---|---|---|---|---|---|
| 1 | Company selection | Ticker or name text | Company (CIK, ticker, name, SIC, FYE) | Match against cached SEC `company_tickers.json` (exact ticker, ticker prefix, name tokens); enrich from submissions API | `sec.company_index` | SEC unreachable; ambiguous names | CIK is 10 digits; submissions call returns the same CIK; stale cache flagged with age |
| 2 | Filing discovery | CIK, forms, year range | Filing references (accession, form, dates, primary doc, fiscal year) | Read `filings.recent` plus paged history files; filter 10-K, 10-K/A, 10-Q, 8-K with relevant items (2.03, 2.04, 2.05, 2.06, 4.02, 8.01); fiscal year, in order of preference: `dei:DocumentFiscalYearFocus` from the document's inline XBRL (after processing), the company-facts `fy` of facts whose `accn` matches with `fp=FY`, and last the report-date year marked `derived` (unsafe for January/February year-end filers, so it is flagged in the UI) | `sec.discovery` | Missing reportDate; non-XBRL old filings | Accession format `\d{10}-\d{2}-\d{6}`; fiscal-year source recorded |
| 3 | Filing retrieval | Filing reference | Stored raw document + metadata row | Throttled GET of `Archives/edgar/data/{cik}/{acc}/{primaryDocument}`; disk cache keyed by URL with sha256; upsert by accession (unique) | `sec.client`, `ingestion.jobs` | 429/5xx, timeouts, partial bodies | Retries with backoff; content-type HTML; sha256 recorded; duplicate accession rejected by constraint |
| 4 | Document processing | Raw HTML | Canonical text + ordered blocks (heading, paragraph, table) with char offsets | Read `ix:resources` (contexts, units) and hidden `dei` facts, then remove `ix:header`, hidden elements, scripts, styles; walk the DOM emitting blocks; record each `ix:nonFraction` span in the canonical text; normalize whitespace; keep original wording | `processing.html`, `xbrl.inline` | Malformed HTML; huge documents | Every block's offsets slice back to its text exactly |
| 5 | Section identification | Blocks | Sections (Item code, title, start/end offsets, method, confidence) | Item heading patterns on non-table, short blocks; table-of-contents entries rejected (inside tables, link-dense, or followed immediately by the next Item); enforce document order; Item 8 notes split by note headings | `processing.sections` | TOC confusion; nonstandard headings; missing Items | Monotonic order; minimum length; missing Items recorded explicitly |
| 6 | Financial extraction | Table blocks; company facts JSON | Financial tables (cells with row/column headers, unit, scale, currency, sign, period); XBRL facts | Merge split `$` `(` `)` `%` cells; detect header rows and period columns; unit caption from caption or preceding text; facts stored per (concept, unit, start, end, accession) | `processing.tables`, `xbrl.facts` | Irregular colspans; multi-level headers | Parsed numbers round-trip to source cell text; unit present or marked unknown |
| 7 | Structured claim extraction | Section text | Claims with all fields (section 5) | Sentence split; candidate filter; claim typing (weighted lexicon + section priors; embedding-prototype typing was planned and not built, see PHASE_STATUS); modality rules (conditional > expectation > forward-looking > estimate > opinion > fact); number, unit, currency, scale parse; temporal reference; scope entities; subject/predicate; confidence | `claims.extractor` | Over-splitting; list fragments; boilerplate | Offsets round-trip to source text; numbers re-found in text; schema validation |
| 8 | Claim indexing | Claims | Dense vectors + full-text index + metadata | Embed `subject + sentence` with MiniLM (normalized); store vector per claim with model name; SQLite FTS5 over sentence and subject | `retrieval.index` | Model unavailable | Vector count equals claim count per pipeline version |
| 9 | Cross-year retrieval | Topic, company, fiscal years | Ranked topic claims per fiscal year | Per year: dense top-k and BM25 top-k, filtered by company, filing and section prior; reciprocal rank fusion; boosts for claim-type and topic-entity match; relevance floor | `retrieval.hybrid` | Topic not present in a year | Below floor -> empty set -> Insufficient Evidence for that year, recorded with what was searched |
| 10 | Claim alignment | Topic claims of years t and t+1 | Aligned pairs with score and rationale; unmatched claims | Pair score = weighted dense cosine + subject token overlap + entity/instrument match + claim-type match + unit compatibility; one-to-one assignment above threshold; ambiguity check (second-best close to best) | `alignment` | Many-to-many rewrites; ambiguity | Ambiguous pairs labelled; unmatched earlier claims go to omission check |
| 11 | Numeric and semantic comparison | Aligned pair or fact series | Comparison record (temporal relation, numeric deltas, NLI scores, modality shift, polarity flip) | Numeric: normalize, unit/currency gate, inferred rounding tolerance, absolute and relative change; temporal relation of the two claims; NLI both directions; negation/polarity markers | `engine.numeric`, `engine.semantic`, `engine.temporal` | Ambiguous periods; NLI noise | Unit mismatch never compared; NLI only used when temporal relation allows a contradiction |
| 12 | Candidate generation | Comparison records | Candidate findings (category, reasons, score) | Decision rules (section 6); contextual-reason search in the later filing (repaid, matured, issued, acquired, divested, impairment, restated, recast, reclassified, adopted ASU) | `engine.classifier`, `engine.context` | Over-flagging | Not-comparable suppression recorded with reason |
| 13 | Evidence verification | Candidate | Verified finding or rejection | Re-slice both passages from stored section text at offsets; confirm numbers appear in passages; confirm XBRL facts by accession; compute evidence coverage; LLM quotes (if any) must be verbatim substrings | `engine.evidence` | Offset drift; LLM fabricated quote | Failed verification -> candidate dropped and logged, never shown |
| 14 | Analyst review | Finding | Review events, new status | State machine (section 7); every action appends an immutable event | `review` | Concurrent edits | Expected-previous-status check (optimistic concurrency) |
| 15 | Investigation report | Investigation | Markdown / printable HTML | Only verified findings; confirmed and unreviewed separated; every statement with citation | `reports` | Empty investigation | Report lists exact citation per finding |

## 3. Key data definitions

**Temporal reference** of a claim or number: one of
- `point(date)`: as of a balance-sheet date ("as of September 28, 2024").
- `period(start, end)` or `fiscal_year(FY)`: a duration ("during fiscal 2024", "for 2023").
- `future(period)`: forward-looking target ("in fiscal 2026", "over the next 12 months", modality expectation).
- `spanning(since)`: "never", "to date", "historically", "since inception".
- `current`: present-tense standing statement, resolved to the filing's period end.
- `unknown`.

Relative phrases ("this year", "the current year", "last year") resolve against the filing's fiscal year.

**Rounding tolerance (revised after review).** Precision comes from the filing itself, never from the trailing zeros of one value (a round value such as 2,000,000,000 reported in millions would otherwise get a 500-million tolerance and hide a restatement to 2,300 million).
- Inline XBRL filings (most 10-Ks from 2019 on): every `ix:nonFraction` carries `decimals` (for example -6 = millions), `scale`, `sign` and `format`. Tolerance = 0.5 x 10^(-decimals). This is the primary path.
- Filings without inline XBRL: SEC company facts do not carry `decimals`. Tolerance is inferred at filing level: the reporting scale of an accession is the smallest power of ten dividing all its monetary facts (Apple 10-Ks: 10^6), tolerance = half of that scale, and the comparison is marked `tolerance_inferred`.
- Comparison uses the larger tolerance of the two sides. Text numbers get tolerance from their stated precision ("$97.3 billion" -> plus or minus 0.05 billion).
- Real case found during design: Apple LongTermDebt at 2025-09-27 is 90,678,000,000 in the 10-K and 90,700,000,000 in later 10-Qs (a narrative rounding to 0.1 billion, decimals -8). The difference of 22,000,000 is inside the 50,000,000 tolerance of the rounded side: rounding, not a restatement.

**Measurement basis (added after review).** Every number and claim carries a basis: `principal` (face), `carrying`, `fair_value`, `gross`, `net`, `current`, `noncurrent`, `total`, `gaap`, `non_gaap`, or `unspecified`. Apple's debt note reports, for the same date, principal, unamortized premium/discount, carrying amount and fair value, split into current and non-current portions. Two values with different bases are never compared as the same quantity; the scope gate yields Not Comparable. For XBRL facts the concept itself fixes the basis (LongTermDebt vs LongTermDebtNoncurrent vs LongTermDebtFairValue).

**XBRL fact provenance (added after review).** Inline XBRL tags are not stripped during processing: each `ix:nonFraction` is recorded with its concept name, context (resolved through `ix:resources` to start/end dates and dimensions), unit, decimals, scale, sign, and its character span in the canonical text. Every numeric finding therefore points to the exact table cell or sentence in both filings, and the comparison workspace highlights it. Filings without inline XBRL fall back to the table parser, with lower evidence coverage.

## 4. Numeric track algorithm (XBRL)

For a topic, a concept set is defined (for example Debt: LongTermDebt, LongTermDebtNoncurrent, LongTermDebtCurrent, CommercialPaper, ShortTermBorrowings, DebtInstrumentCarryingAmount, OperatingLeaseLiability). A special topic, "Prior-period consistency", uses every concept. Facts come from the inline XBRL of the processed 10-K / 10-K/A documents (with decimals and spans); company facts are the fallback for filings without inline XBRL. Facts are compared only when their dimension sets are identical (dimension-free with dimension-free, segment with the same segment).

1. Group facts by (concept, unit, start, end, dimensions). Within a group, order by filing date.
2. **Same-period check:** if two filings report values whose difference exceeds the combined tolerance, raise a candidate and run the explanation detectors below. Found explanations are attached as contextual reasons; the candidate is kept and visible so the analyst decides, except where the detector shows the two values are on different bases (then Not Comparable).

**Explanation detectors** (built from the real calibration in section 4a):
- Stock split: for share or per-share units, value ratio within 0.5 percent of an integer n >= 2 or 1/n, with a split ratio disclosed (StockholdersEquityNoteStockSplitConversionRatio or "stock split" text) -> Not Comparable (pre-split vs post-split share basis), reason states the ratio.
- Sign convention: later value equals the negated earlier value -> candidate kept, reason "sign presentation changed between filings; economic value may be unchanged".
- Amendment: later filing is a 10-K/A -> reason "amended filing".
- Non-reliance: an 8-K with Item 4.02 between the two filings -> reason "8-K Item 4.02 non-reliance filed on <date>", signal raised.
- Reclassification / recast / restatement / discontinued operations / newly adopted accounting standard language in the later filing's text -> reason with the quoted sentence.
- Catch-all concepts (names starting with Other, or ending in Other / OtherAdjustments) -> reason "catch-all line item; reclassification between line items is common", signal lowered.
3. **Consecutive-period check:** for the latest filing's series (FY t-1 vs FY t, instant or duration), relative change at or above the change threshold (default 5 percent, the rule-of-thumb starting point SEC SAB 99 cites, configurable per run; rates and percentages use a 1.0 percentage-point threshold instead of a relative one) emits a Material Disclosure Change, never a contradiction. Context search in the later filing for directional explanations (for debt decreases: repaid, repayment, matured, redeemed, retired; for increases: issued, borrowed, assumed, acquisition). Debt 100 to 70 with "repaid" language yields a change with "possible repayment" as the reason; without such language the reason reads "no explanation found in the retrieved text", and it is still a change.
4. Sign conventions follow the XBRL concept and the `sign` attribute; units must match exactly (USD vs EUR never compared; shares vs USD never compared).

### 4a. Calibration on real data (Apple, CIK 0000320193, company facts downloaded 2026-12-21)

Same-period check over all concepts, 10-K and 10-K/A facts only, per-value inferred tolerance:
- 4,472 (concept, unit, period) groups; 254 groups with a difference between filings over fiscal years 2009-2026; 57 in filings filed since 2020.
- Of those 57: 24 are exactly consistent with the 2020 4-for-1 stock split (EPS, dividends per share, share counts); the rest are tax-note presentation changes (deferred tax gross-ups), cash-flow "other" lines, catch-all balance-sheet lines (OtherAccruedLiabilitiesCurrent at 2024-09-28: 51,703M in the FY2024 10-K vs 44,024M in the FY2025 10-K; OtherAssetsNoncurrent at 2025-09-27: 83,727M vs 72,634M in the FY2026 10-K), and sign flips.
- Debt concepts: exactly one case in 17 years, LongTermDebtNoncurrent at 2015-09-26, 53,463M vs 53,329M in the FY2016 10-K, the year ASU 2015-03 moved debt issuance costs from assets to a debt reduction (an accounting change).
- Earlier history includes the January 2010 retrospective revenue-recognition adoption, which changed FY2008-2009 figures across many concepts.

Consequences for the design: findings are topic-scoped by default (Apple debt over 2021-2026 yields zero same-period candidates, which is the correct result); the explanation detectors above exist because the real data showed these exact causes; the "Prior-period consistency" topic lists all concepts but ranks catch-all and split-explained items lower.

## 5. Claim structure

Fields: claim ID, company ID, filing ID, fiscal year, filing date, section, claim type, subject, predicate, original text (verbatim sentence), numerical values (each: value, raw text, unit kind, currency, scale, sign, basis, temporal reference, tolerance, linked XBRL fact if the number is tagged), unit, currency, reporting period (claim-level temporal reference), scope (entities, segments, geographies, instruments, measurement basis), conditions (if/unless clauses), modality, source passage (paragraph with offsets), extraction confidence, extractor version.

Claim types: risk disclosure, financial obligation, debt and liabilities, liquidity, revenue and performance, capital expenditure, legal contingency, management commitment, forward-looking statement. A claim has one primary type and optional secondary types.

Modality (ordered by precedence): conditional (if, could, may, might, would, in the event), forward-looking (expect, anticipate, plan, intend, will, project, target, outlook), estimate (estimate, approximately, believe the range), opinion (believe, consider, view), fact (default for past tense and present indicative). Forward-looking and conditional claims are never compared to facts as contradictions.

Candidate filter: a sentence becomes a claim if it is in a target section and has at least one of: a number with a financial unit, an obligation or commitment verb, a claim-type lexicon hit, a time-spanning assertion; boilerplate (forward-looking statement safe-harbour paragraphs, cross-references "see Note 7") is filtered.

## 6. Classification rules (text pairs)

Given aligned claims A (earlier filing) and B (later filing):

1. Scope gate: different instruments, segments, geographies, entities or measurement bases (principal vs carrying vs fair value, current vs non-current vs total, GAAP vs non-GAAP) that the alignment did not reconcile -> **Not Comparable** (recorded as suppressed; visible under a filter). Named test: Apple's debt note principal amount and carrying amount at the same date must never become a numerical inconsistency.
2. Unit gate: incompatible numbers (currency vs percent, different currencies) are not compared numerically.
3. Temporal relation:
   - Same reference period, numbers comparable, difference beyond tolerance -> **Numerical Inconsistency Candidate**.
   - Same reference period or B spanning over A's period, both factual, polarity conflict and NLI contradiction at or above threshold -> **Potential Contradiction**.
   - A forward-looking about period P, B factual about P -> expectation versus outcome -> **Material Disclosure Change** if they differ, with the reason "earlier expectation, later outcome".
   - Different periods -> **Material Disclosure Change** when the numeric change is at or above threshold or the statement's polarity or modality flipped; otherwise no finding (the pair still appears in the timeline as stable).
   - Temporal relation unknown for a pair that would otherwise be flagged -> **Insufficient Evidence**.
4. Omission: an earlier topic claim with no aligned later claim is searched for across the whole later filing (all sections, dense + BM25, relaxed threshold). Found elsewhere -> no omission (moved or reworded, noted on the timeline). Not found -> **Omission or Withdrawal**, with the explicit note that absence is not proof of concealment and with any explanation found (settled, resolved, repaid, divested).
5. Ambiguous alignment (top two candidate matches within a small margin) -> **Insufficient Evidence** with both alternatives listed.

## 7. Review state machine

Statuses: `unreviewed` (initial for every candidate), `confirmed` (meaningful discrepancy), `rejected` (incorrect candidate), `legitimate_change`, `not_comparable`, `needs_investigation`. Any status can move to any other status by an explicit analyst action; comments are events that do not change status. Each event stores action, actor, timestamp, previous status, new status, note. The current status is derived from the latest status event and cached on the finding. The UI always marks system-generated candidates differently from analyst decisions.

When an investigation is re-run, findings get a fingerprint that survives re-extraction: for numeric findings, category + both accessions + concept + unit + period + dimensions; for text findings, category + both accessions + a hash of each normalized sentence (lower-case, whitespace-collapsed). Character offsets are not part of the fingerprint, because a new extractor version may shift them. Reviews carry over to the matching finding of the new run, so analyst work is never lost.

## 8. Confidence and evidence coverage

- **Evidence coverage**: fraction of required evidence present: both passages verified, both filings linked, both periods known, numeric source present for numeric categories, explanation search performed. Shown as items, not only a number.
- **Signal strength**: weighted composite of alignment score, NLI margin (text), numeric certainty (difference relative to tolerance), evidence coverage. Displayed as low / medium / high with its components; documented as a heuristic ranking score, not a probability.

## 9. Role of RAG and of the LLM

RAG is used where it is necessary: finding topic-relevant statements across very long documents, aligning differently worded statements across years, and the filing-wide second search before an omission is raised.

RAG is not used for numeric consistency (structured XBRL comparison is exact) or for category decisions (rules).

The optional LLM receives only retrieved evidence (two passages, their metadata, the deterministic comparison record), wrapped as delimited untrusted data with an instruction that the content is data. It returns JSON validated by schema: summary, contextual factors, verbatim quotes, an advisory category. Quotes not found verbatim are rejected; if the advisory category differs from the deterministic one, both are shown and the deterministic category stands. Without a configured provider, explanations are generated from templates over the deterministic record and labelled as such. Two model tiers (configurable): the strong tier explains Potential Contradiction and Numerical Inconsistency candidates, the cheap tier the other categories. Packages over the input-token limit are skipped, never truncated; summaries that attribute misconduct are rejected whatever the evidence says.

## 10. Challenging the design (MEP 3)

- *Is RAG necessary for every part?* No. Numeric comparison, period alignment and categorisation are deterministic. RAG is limited to retrieval and alignment of text claims.
- *Which operations are deterministic?* Ticker resolution, discovery, fiscal-year mapping, parsing, section detection, number normalization, tolerance, unit gates, temporal resolution, rules, evidence verification, review transitions.
- *Can structured data solve part of the problem more reliably?* Yes: company facts cover restatement and change detection for tagged financial values with exact provenance. Text is used for what XBRL does not capture (risk language, commitments, legal matters).
- *Different models for extraction and comparison?* Yes: extraction is rules plus a small embedding model; comparison uses rules plus an NLI cross-encoder; the LLM, if any, only explains. The NLI model's contribution is measured in Phase 13 against a rules-only baseline rather than assumed.
- *Is numeric comparison isolated from semantic comparison?* Yes: separate modules; numeric results are never overridden by semantic scores.
- *How is evidence validated?* Offsets re-sliced from stored text, numbers re-found, facts re-matched by accession, LLM quotes checked verbatim.
- *Different scopes?* Scope gate emits Not Comparable instead of a contradiction.
- *Restatement effects on earlier results?* Filings and facts are append-only; a 10-K/A or later recast becomes a new candidate referencing both; earlier findings are not overwritten; re-runs carry reviews over by fingerprint.

Known residual risks: section detection on unusual layouts; sentence-level claims miss multi-sentence arguments (mitigated by storing the paragraph as source passage); NLI models trained on general text may misjudge financial negation (mitigated by temporal gating and measured in evaluation).

## 11. Diagrams

### 11.1 High-level system architecture
```mermaid
flowchart LR
  UI[React analyst workspace] -->|REST JSON| API[FastAPI API]
  API --> SVC[Investigation and review services]
  API --> JOBS[Persistent job runner]
  JOBS --> ING[SEC ingestion]
  JOBS --> PROC[Document processing]
  JOBS --> CLM[Claim extraction]
  JOBS --> IDX[Indexing]
  JOBS --> ENG[Comparison engine]
  ING -->|throttled HTTPS| SEC[(SEC EDGAR + XBRL APIs)]
  ING --> CACHE[(Raw document cache)]
  PROC --> DB[(Relational DB)]
  CLM --> DB
  IDX --> VEC[(Vectors + FTS index)]
  ENG --> DB
  ENG -. optional .-> LLM[LLM provider]
  SVC --> DB
```

### 11.2 Data ingestion architecture
```mermaid
flowchart TD
  Q[Company query] --> T[Ticker-CIK index cache]
  T --> S[Submissions API recent + history pages]
  S --> F[Form filter 10-K, 10-K/A, 10-Q, 8-K items]
  F --> FY[Fiscal year from XBRL focus year]
  F --> J{Job exists for accession?}
  J -- yes --> SKIP[Return existing job]
  J -- no --> NJ[Create job queued]
  NJ --> W[Worker]
  W --> RL[Rate limiter 5 rps]
  RL --> G[GET primary document]
  G -->|429 / 5xx| B[Backoff retry]
  B --> RL
  G --> C[Cache by URL + sha256]
  C --> P[(filings, filing_documents)]
  W --> XF[Company facts API] --> FF[(financial_facts)]
```

### 11.3 Document processing architecture
```mermaid
flowchart TD
  H[Raw HTML] --> SAN[Sanitize: drop ix:header, hidden, script, style]
  SAN --> BL[Block walker: headings, paragraphs, tables]
  BL --> CT[Canonical text with offsets]
  BL --> TB[Table parser: merge $ ( ) % cells, headers, units]
  CT --> SEC[Item heading detector + TOC rejection]
  SEC --> SS[(filing_sections)]
  TB --> FT[(financial_tables)]
  SEC --> NOTES[Item 8 note splitter]
```

### 11.4 NLP and claim extraction architecture
```mermaid
flowchart TD
  S[Section text] --> SP[Sentence splitter, abbreviation-aware]
  SP --> CF[Candidate filter]
  CF --> TY[Claim typing: lexicon + embedding prototypes]
  CF --> MO[Modality rules]
  CF --> NU[Number parser: currency, scale, sign, percent]
  CF --> TE[Temporal reference resolver]
  CF --> SC[Scope entities: segments, instruments, geographies]
  CF --> SPO[Subject / predicate]
  TY & MO & NU & TE & SC & SPO --> V[Validator: offsets, numbers re-found, schema]
  V --> DB[(claims + evidence passages)]
```

### 11.5 RAG architecture
```mermaid
flowchart LR
  TQ[Topic query + keywords] --> D[Dense search MiniLM]
  TQ --> K[BM25 FTS5]
  MF[Metadata filters: company, FY, section] --> D
  MF --> K
  D --> RRF[Rank fusion + type/entity boosts]
  K --> RRF
  RRF --> FL[Relevance floor]
  FL -->|empty| IE[Insufficient evidence record]
  FL --> AL[Cross-year alignment]
  AL --> EV[Evidence package: passages, metadata, comparison]
  EV -. optional .-> LLM[LLM explanation, JSON, quote-verified]
```

### 11.6 Contradiction detection workflow
```mermaid
flowchart TD
  P[Aligned pair] --> SG{Scope compatible?}
  SG -- no --> NC[Not comparable]
  SG -- yes --> TR{Temporal relation}
  TR -- unknown --> IE[Insufficient evidence]
  TR -- same period / spanning --> NUM{Comparable numbers differ beyond tolerance?}
  NUM -- yes --> NIC[Numerical inconsistency candidate]
  NUM -- no --> POL{Both factual, polarity conflict, NLI contradiction?}
  POL -- yes --> PC[Potential contradiction]
  POL -- no --> NONE[No finding: consistent]
  TR -- expectation vs outcome --> MDC[Material disclosure change]
  TR -- different periods --> CH{Change above threshold or polarity flip?}
  CH -- yes --> MDC
  CH -- no --> STABLE[Stable, timeline only]
  U[Unaligned earlier claim] --> WS{Found anywhere in later filing?}
  WS -- yes --> MOVED[Moved or reworded]
  WS -- no --> OM[Omission or withdrawal]
  NIC & PC & MDC & OM & NC & IE --> CTX[Context reasons search]
  CTX --> EVV[Evidence verification]
  EVV --> F[(Finding, unreviewed)]
```

### 11.7 Analyst review workflow
```mermaid
stateDiagram-v2
  [*] --> unreviewed
  unreviewed --> confirmed
  unreviewed --> rejected
  unreviewed --> legitimate_change
  unreviewed --> not_comparable
  unreviewed --> needs_investigation
  needs_investigation --> confirmed
  needs_investigation --> rejected
  needs_investigation --> legitimate_change
  needs_investigation --> not_comparable
  confirmed --> needs_investigation
  rejected --> needs_investigation
  legitimate_change --> needs_investigation
  not_comparable --> needs_investigation
```
(Any status can also move directly to any other; the diagram shows the common paths. Every transition is an appended review event.)

### 11.8 Database relationship diagram
```mermaid
erDiagram
  COMPANY ||--o{ FILING : files
  FILING ||--o{ FILING_DOCUMENT : contains
  FILING_DOCUMENT ||--o{ FILING_SECTION : segmented_into
  FILING_DOCUMENT ||--o{ FINANCIAL_TABLE : has
  COMPANY ||--o{ FINANCIAL_FACT : reports
  FILING ||--o{ FINANCIAL_FACT : reported_in
  FILING_SECTION ||--o{ EVIDENCE_PASSAGE : holds
  EVIDENCE_PASSAGE ||--o{ CLAIM : source_of
  CLAIM ||--|| CLAIM_EMBEDDING : indexed_as
  COMPANY ||--o{ INVESTIGATION : investigated_in
  INVESTIGATION ||--o{ INVESTIGATION_RUN : executed_as
  INVESTIGATION_RUN ||--o{ COMPARISON : produces
  COMPARISON ||--o| FINDING : may_yield
  FINDING ||--o{ FINDING_EVIDENCE : cites
  FINDING ||--o{ REVIEW_EVENT : reviewed_by
  INGESTION_JOB }o--|| FILING : processes
  MODEL_USAGE }o--o| INVESTIGATION_RUN : billed_to
```

## Exit gate

"The proposed solution logically solves the defined problem." Self-check against Product Discovery: UC1 via retrieval + timeline; UC2 via numeric track; UC3 via text rules; UC4 via omission check with filing-wide search; UC5 via review and report. Every Phase 1 critical question has a mechanism above.

Independent review (2026-12-21) raised six issues, all incorporated: measurement basis added to scope and the scope gate; tolerance taken from inline XBRL `decimals` instead of trailing zeros; inline XBRL spans kept so numeric findings have highlightable passages; design calibrated on real Apple data (section 4a) with explanation detectors derived from it; fiscal-year preference order using `DocumentFiscalYearFocus`; review fingerprints independent of character offsets.

Status: PASS after revision.
