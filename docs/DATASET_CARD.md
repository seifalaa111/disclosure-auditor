# Dataset card

The data the product reads and the data it was evaluated on. Measured figures come from
`evaluation/results/dataset_profile.md` (`python evaluation/profile_dataset.py`).

## Sources

| Item | Detail |
|---|---|
| Source | SEC EDGAR: the company index (`company_tickers.json`), each company's submissions history, filing documents under `/Archives/edgar/data/`, and the XBRL company facts API. |
| Documents | Annual reports on Form 10-K (also 10-K/A and 10-KT), primary HTML document with inline XBRL. 10-Q filings are listed but not compared; 8-K filings between two reports are read only as context (for example Item 4.02, non-reliance on earlier statements). |
| Language | English (US). The claim lexicon, period rules and number parser are English only. |
| Domain | US public-company financial disclosure: debt and borrowings, liquidity, capital returns, legal proceedings, risk factors and the other topics in `backend/app/retrieval/topics.py`. |
| Collection | Fetched on demand by the application (`backend/app/sec/`), at most 5 requests per second, with a declared User-Agent from `SEC_USER_AGENT` (a generic default when unset), cached on disk under `DATA_DIR`. Nothing is scraped from other sites. |
| Permissions | EDGAR filings are public records published by the SEC for public access. SEC's fair-access policy asks automated clients to declare a User-Agent and stay under 10 requests per second; the client does both. The filings themselves are not redistributed in this repository: the evaluation files hold only the sentences that were labelled, with accession numbers and offsets so they can be re-read from EDGAR. |
| Versions | Each filing is identified by its accession number (for example `0000909832-26-000093`), which never changes on EDGAR; an amendment is a new accession. Every processed text, section, claim and finding stores the accession, document, section and character offsets, and the pipeline and extractor versions (`PIPELINE_VERSION`, `EXTRACTOR_VERSION` c8). |

## The evaluation data

Three companies, three consecutive 10-K reports each, chosen as large US filers with different fiscal calendars (Costco
ends near 31 August, Target near 31 January, Starbucks on the Sunday nearest 30 September):

| Company (CIK) | Fiscal years | Size of the three primary documents | Statements (c8 claims) | Labelled items |
|---|---|---|---|---|
| Costco (0000909832) | FY2024, FY2025, FY2026 | 1.44 to 1.50 MB each; 210,000 to 215,000 characters of text | 476, 487, 506 | 128 (93 held-out pairs, 22 one-sided, 13 more statements later) |
| Target (0000027419) | FY2023, FY2024, FY2025 | 1.93 to 2.06 MB; 214,000 to 242,000 characters | 373, 428, 464 | 68 (54 pairs, 14 one-sided) |
| Starbucks (0000829224) | FY2024, FY2025, FY2026 | 3.08 to 3.30 MB; 349,000 to 381,000 characters | 836, 722, 752 | 102 (58 pairs, 44 one-sided) |

Profile (c8):

- **Text lengths**: median statement 146 to 181 characters, 95th percentile 337 to 419, longest under 1,500 by rule.
  In tokens, the longest of 5,044 statements is 239 MiniLM tokens (limit 256).
- **Duplicates**: sentences repeated inside one filing (Item 7 and Item 8 often state the same fact): Costco 0 to 4 per
  filing, Target 6 to 10, Starbucks 21 to 31. Evaluation reports both item and distinct-text accuracy for this reason.
- **Missing or failed records**: every filing processed successfully; 0 figures without a parsed value; the 10-K
  sections were found in every filing (23 to 42 sections per filing).
- **Label coverage**: Costco 81 same, 24 change, 12 present, 6 changed, 5 absent (capital returns and debt topics);
  Target 48 same, 6 change, 6 changed, 5 absent, 3 present (debt); Starbucks 56 same, 2 change, 19 absent, 18
  present, 7 changed (debt). No real item was labelled contradiction or numerical inconsistency, so those classes are
  covered only by the SYNTHETIC set (40 cases, 6 per type plus 4 insufficient).
- **Label quality**: one annotator (the build agent), following `evaluation/LABEL_GUIDE.md`, from the filing text, with a
  note per non-trivial label citing the offset that justifies it. Blind to predictions; no second annotator.
- **Processing cost**: 6.4 to 13.9 seconds per filing on a laptop CPU (download excluded); a run over three filings and
  one topic takes 3.0 to 7.1 seconds.

Retrieval relevance labels: 103 pooled statements, on topic or not (`evaluation/real/retrieval/`).

## Privacy, sensitive content, copyright

- **Personal data**: 10-K filings name executives and directors, as required by law. The product does not extract, index
  or display people as a category; statements are chosen by topic. No private data is collected from users; the only
  personal datum the application handles is the contact in the SEC User-Agent, which the operator sets and which is
  never sent anywhere but SEC.
- **Sensitive content**: filings discuss litigation and risk. The product never asserts misconduct: categories are
  "potential" and "candidate", and language-model output that asserts fraud is rejected (`backend/app/llm/explain.py`).
- **Copyright**: works of the US government are not copyrighted, but filings are written by the companies. The
  repository keeps only short labelled excerpts for evaluation, with their source, which is limited quotation for
  research; the application shows passages from documents the user fetches from EDGAR.

## Contamination

- The two encoders cannot have seen the test text: all-MiniLM-L6-v2 was trained on public sentence-pair collections
  assembled in 2021 and earlier, and nli-deberta-v3-xsmall on SNLI and MultiNLI (crowd-written sentence pairs, not
  filings), while the evaluated filings are from fiscal 2023 to 2026.
- Hosted language models (Gemini, Groq) may have seen earlier filings of the same companies. They make no decision in
  the product, so contamination cannot change a measured result; their explanations are checked against the evidence.
- The engine itself is rules plus pretrained models and was not trained on any label. Leakage risk is in the
  development process instead: fixes made after reading a set's errors. That is why every set has a held-out number
  measured before any fix (`docs/EVALUATION_REPORT.md`, section 1).

## Rebuilding the data

Nothing here needs a download script: start the application and fetch the same accessions, or run
`python evaluation/profile_dataset.py` after processing them. The labelled sentences are re-located by accession and
offsets (`evaluation/real/<company>/sheet.jsonl`).
