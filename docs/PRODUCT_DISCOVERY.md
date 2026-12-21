# Product Discovery

Phase 1 deliverable. Defines the problem before any architecture is chosen.

## 1. Problem definition

A public company describes the same exposures and obligations every year in its 10-K: its debt, its lawsuits, its liquidity, its risks, its commitments. The wording, placement and numbers drift between years. Most drift is legitimate (debt was repaid, a lawsuit settled, a segment was sold). A small part is not: a prior-year figure silently changes in a later filing, a historical fact is described differently, a commitment disappears without explanation.

Finding that small part today means reading several 300-page documents side by side. Keyword search finds the word "debt" 400 times but cannot tell whether two sentences talk about the same instrument, the same scope and the same period. Generic AI summarizers produce conclusions with no traceable source, which an analyst cannot use.

The product reduces the reading burden to a ranked set of evidence pairs, each explained and each traceable to the exact passage in the SEC filing, while leaving the judgement to the analyst.

## 2. Target persona

**Financial research analyst / corporate disclosure analyst** (equity research, credit research, forensic accounting, audit support, compliance).

- Reads 10-K and 10-Q filings weekly; knows what Item 1A and Item 7 are; knows a restatement from a reclassification.
- Works under time pressure across many issuers; needs to defend every conclusion to a reviewer or client with a citation.
- Distrusts black-box outputs; will reject the tool after the first unsupported or exaggerated claim.
- Works on a desktop with a large screen, often two; sometimes checks a queue from a laptop or tablet.

Secondary: a reviewing manager who reads the analyst's confirmed findings and the exported report.

## 3. User pain points

1. Filings are long; the relevant statements for one topic are spread across Items 1, 1A, 7, 7A, 8 and the notes.
2. The same subject is worded differently between years ("term debt", "long-term debt", "senior notes"), so keyword diffs fail.
3. Numbers need context: units ("in millions"), sign conventions (parentheses), period (as-of date vs fiscal year), scope (consolidated vs segment), basis (GAAP vs non-GAAP).
4. Prior-year comparatives in a later filing may not match what was originally reported (recast or restatement), and nothing highlights that.
5. Removed disclosures are invisible: you cannot search for text that is no longer there.
6. Existing AI tools return confident prose without sources; the analyst must redo the work to verify it.

## 4. Primary use cases

- UC1 Topic evolution: "How did Company X describe its debt from FY2021 to FY2024?" Chronological, sourced.
- UC2 Prior-period consistency: "Does any later filing report a different figure for a period that an earlier filing already reported?" (restatement / recast detection from XBRL facts and tables.)
- UC3 Statement consistency: "Do any two statements about the same subject and the same period disagree?"
- UC4 Withdrawn disclosures: "Which risks or commitments disappeared, and is there an explanation elsewhere in the later filing?"
- UC5 Review and report: triage candidates, record decisions with notes, export an evidence-backed report.

## 5. User journey

1. Analyst opens the application; the dashboard shows open investigations, the review queue and recent filing processing.
2. Searches a company by ticker or name (resolved against SEC's ticker-CIK list).
3. Opens the company workspace: identity (name, CIK, ticker, SIC, fiscal year end), filing history by fiscal year, processing state per filing, past investigations.
4. Starts a new investigation: picks a topic (catalog or custom text), fiscal-year range, optionally specific filings; sees what will be fetched and processed.
5. Starts the analysis; sees real progress per stage (fetch, parse, extract, index, compare) with recoverable failures.
6. Sees the results: disclosures found per year, a chronological timeline, and candidate findings grouped by category with evidence completeness.
7. Opens a finding in the comparison workspace: earlier passage left, later passage right, highlighted spans, section and filing metadata, numbers normalized side by side, why they were matched, why the system flagged it, which contextual explanations it checked.
8. Opens the original SEC document at the passage.
9. Records a decision: confirm discrepancy, reject, legitimate business change, not comparable, needs more investigation; adds a note.
10. Exports an investigation report that lists only what it can source, separating analyst-confirmed findings from unreviewed candidates.

## 6. Answers to the critical product questions (MEP 2.6)

**What exactly constitutes a contradiction?**
Two statements by the same issuer that cannot both be true, about the same subject, the same scope, the same basis, and the same or overlapping time reference. Statements about different points in time that differ are changes, not contradictions. Concretely the product treats as potential contradictions:
- A later filing reports a different value for a period an earlier filing already reported (same concept, same start/end dates, same unit and scope) beyond rounding tolerance. This surfaces as a Numerical Inconsistency Candidate.
- A later filing describes a past period or event in a way that negates the earlier description of that same period or event.
- A time-spanning assertion ("we have never", "to date", "historically") that negates something an earlier filing disclosed as having happened.
Everything else that differs is at most a Material Disclosure Change, an Omission/Withdrawal, or Not Comparable.

**Which information needs to be extracted?**
Per claim: subject, predicate, claim type, modality, numbers with unit/scale/currency/sign, the period the claim refers to (not the filing's period), scope (entity, segment, geography, instrument), conditions, and its exact location. Per filing: accession, form, dates, fiscal year and period end, sections with offsets, tables with headers/units, XBRL facts with their own period dates.

**Which information needs to remain in its original context?**
The verbatim sentence, its surrounding paragraph, its section, and for numbers the table row and column headers and the unit caption. Claims store offsets into the stored section text so the analyst sees exactly what the company wrote; structured fields are never shown without the source text next to them.

**What makes two claims comparable?**
Same issuer; subject alignment (lexical + semantic + entity/instrument match); compatible scope; compatible unit and currency after normalization; compatible measurement basis; and a known temporal relation (same period, adjacent periods, or one time-spanning). Missing any of these yields Not Comparable or Insufficient Evidence, never a contradiction.

**How should different fiscal periods be aligned?**
By the dates the statement refers to, not by the filing year. Fiscal years are taken from the filing's period of report and the issuer's fiscal year end (Apple's FY2024 ends 2024-09-28). XBRL facts are aligned on (concept, unit, start date, end date, dimension-free). The `fy` field in SEC companyfacts is the fiscal year of the reporting filing, not of the fact, so it is never used to align periods.

**How do we handle financial restatements?**
Never overwrite: every filing and every fact keeps its own accession. When a later filing reports a different value for the same period, the product creates a Numerical Inconsistency Candidate and checks for explanations: the later filing is an amendment (10-K/A), an 8-K Item 4.02 (non-reliance) exists, the later filing mentions restatement, recast, reclassification, discontinued operations or adoption of a new accounting standard. Those explanations are shown, never used to silently drop the candidate.

**How should numerical differences be evaluated?**
Deterministically. Normalize sign, scale and unit; refuse to compare different currencies or units; compute absolute and relative change; apply a rounding tolerance from the reported precision (a value reported in millions can differ by up to 0.5 million from rounding). Same-period differences beyond tolerance are inconsistency candidates. Different-period differences are changes, ranked by relative size, and checked against explanatory language (repaid, matured, issued, acquired, divested, impairment).

**How can an analyst verify a finding?**
Every finding shows the two verbatim passages, their filing (accession, form, filing date, fiscal period), section, and a link to the SEC document that scrolls to the passage via a text fragment. Numeric findings also show the raw XBRL fact records. Matching rationale and every check performed are listed. Nothing is shown that cannot be traced.

**What information should be visible immediately?**
Category, subject, the two periods, the one-line quoted change (old value -> new value or old wording -> new wording), the reason it was flagged, evidence completeness, and review status.

**What needs to be one click away?**
Full passages with highlights, section context, the source document, the numeric normalization breakdown, the contextual checks, alignment scores, and review history.

**What should happen when the system has insufficient evidence?**
It says so explicitly: an Insufficient Evidence result listing what was searched (filings, sections, query terms, candidate count) and why no conclusion is possible. It does not guess.

## 7. Product principles

1. Evidence first: no statement without a source passage.
2. Chronological understanding: everything is ordered by the period it describes.
3. Context-aware comparison: comparability is checked before difference.
4. Financial and numerical accuracy: deterministic normalization and comparison.
5. Transparent AI reasoning: every score and check is visible; generated text is visually separate from source text.
6. Human analyst control: candidates stay unreviewed until a person decides.
7. Change is not contradiction: the categories enforce the distinction.
8. Complete source traceability: accession, document, section, offsets.

## 8. Functional requirements

- FR1 Company search by ticker or name against SEC's official ticker-CIK list; company profile from SEC submissions.
- FR2 Filing discovery: 10-K and 10-K/A by fiscal year; 10-Q listed and ingestible; 8-K filtered to restatement-, debt-, impairment- and litigation-relevant items (2.03, 2.04, 2.05, 2.06, 4.02, 8.01).
- FR3 Idempotent, throttled, cached, retried ingestion with persistent job status and failure reasons.
- FR4 Section segmentation (Items 1, 1A, 1B, 1C, 3, 7, 7A, 8) with offsets; table extraction with headers, units, periods, negatives, percentages, footnotes.
- FR5 XBRL company facts ingestion with per-fact provenance.
- FR6 Structured claim extraction (9 types) with modality, numbers, period reference, scope, conditions, confidence.
- FR7 Hybrid retrieval per topic and fiscal year (dense + BM25 + metadata + entity + period + numeric filters).
- FR8 Cross-year alignment of claims and of facts.
- FR9 Comparison engine producing the six categories with full finding fields.
- FR10 Review workflow with the five decisions, notes, and an immutable event history.
- FR11 Investigation report export (Markdown and printable HTML) containing only sourced statements.
- FR12 Settings: model provider, token limits, usage and cost reporting, SEC User-Agent status, thresholds.

## 9. Non-functional requirements

- Provenance: every stored artifact links to accession and document URL; history is append-only for facts, findings and reviews.
- Determinism: the same inputs produce the same findings; model versions and thresholds are recorded per investigation run.
- SEC compliance: declared User-Agent, at most 5 requests per second by default, local cache, no repeat downloads.
- Performance: one 10-K processed (parse, claims, embeddings) in under 3 minutes on a CPU laptop; investigation over 4 fiscal years in under 2 minutes after filings are processed.
- Reliability: jobs survive a restart; failures are recorded with cause and can be retried.
- Security: secrets only from environment; filing text treated as untrusted; LLM output schema-validated and quote-verified; HTML sanitized before display.
- Accessibility: WCAG 2.2 AA contrast, full keyboard operation, visible focus, reduced motion.
- Honesty: confidence is labelled as a heuristic score, not a probability; no fraud language.

## 10. Non-goals

- Not a fraud detector and never labels a company fraudulent.
- Not an investment advisor; no buy/sell/rating output.
- Not a generic PDF summarizer or chatbot; no free-form question answering without evidence.
- Not a replacement for the analyst; it ranks and explains, the analyst decides.
- Does not treat every numeric change as suspicious.
- Does not cover non-SEC filers, foreign-language filings, or 20-F/40-F in this release.

## 11. Key design decisions (product level)

1. Topic-scoped investigations, not whole-filing diffs: the analyst's job is topic-shaped and topic scope keeps findings few and relevant.
2. Structured XBRL facts drive numeric findings; text claims drive risk, commitment and narrative findings. Structured data is more reliable than parsing numbers from prose where both exist.
3. Temporal reference is a first-class field: it is the main tool for separating change from contradiction.
4. Omission findings require a second, filing-wide search before they are raised, so a moved paragraph is not reported as removed.
5. The LLM, when configured, only explains and ranks already-found candidates using retrieved evidence. It never creates a finding by itself and never decides a category against the deterministic checks.
6. Confidence is a transparent composite score with its components shown.

## 12. Definition of a successful product

- An analyst can go from company search to a reviewed, exported finding on real SEC data without leaving the app.
- Every finding can be verified against the SEC document in one click.
- On the labelled evaluation set, the engine separates legitimate changes from contradiction candidates with measured, reported precision and recall per class; on known legitimate changes (for example debt repayment) it does not raise contradictions.
- An experienced analyst would accept the interface as a professional research tool: dense, calm, precise, with source and interpretation never confused.
