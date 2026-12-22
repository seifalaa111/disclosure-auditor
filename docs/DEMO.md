# Live demo

A ten-minute walk through the running application that shows normal use, a difficult case and a graceful failure.
Every step below was run against the real application and real SEC EDGAR by `design/prototype/app-demo.mjs`, which
checks each step through the API as well as on screen; its screenshots are in `docs/demo/`.

```
# backend (terminal 1)
cd backend
.venv\Scripts\python -m app                 # API on http://127.0.0.1:8020

# frontend (terminal 2)
cd frontend
npm run dev                                 # http://127.0.0.1:5180

# the scripted run of this demo (terminal 3, needs Microsoft Edge and playwright-core)
cd design/prototype
node app-demo.mjs <screenshot folder> 8 10 0001094517
```

The scripted run on 2026-12-22 ended `ALL PASS` (11 checks, no page error and no unexpected failed request). The
investigation numbers 8 and 10 are the ones in the development database; on a fresh install, create them first (part 1,
step 1).

## 1. Normal use: what changed in Costco's debt disclosures

1. **Create the investigation** (fresh install only): press Ctrl K, type "Costco", open the company, choose
   *Fetch filing index*, then *New investigation*: topic *Debt and borrowings*, fiscal years 2024 to 2026, *Fetch and
   process*, *Start investigation*. Downloading and processing three 10-Ks takes under a minute on a laptop.
2. **Read the results page** (`docs/demo/demo-1a-investigation.png`): a chronology of the three reports with one mark
   per finding, and the findings list ranked by signal. Say what is not there: no "fraud", no score of a company, only
   candidates for review.
3. **Open F-0001** (`docs/demo/demo-1b-evidence.png`): "Term debt, current portion", a material disclosure change
   from $103.0M to $75.0M (-27.2%). Both sides show the exact passage of each 10-K, its section, accession number and
   character offsets, each marked *Quote verified against the filing text*; *SEC source* opens the document on EDGAR.
   *Why it was flagged* states that this is a change between years, not a contradiction, and lists the context the
   engine found (a possible debt repayment, definition language, 8-K filings between the two reports).
4. **Decide**: press L (*Legitimate change*), add a note with M, then Undo. The finding stays "unreviewed" until an
   analyst acts, and every decision is kept in its history.

## 2. A difficult case: the engine declines to decide (Starbucks credit facility)

Open investigation 10 (Starbucks, debt, FY2024 to FY2026), finding F-0020 (`docs/demo/demo-2-abstain.png`).

- FY2025 says Starbucks *replaced* its 2021 $3.0 billion credit facility with a new 2025 facility; FY2026 describes the
  2025 facility and adds that $150.0 million may be used for letters of credit.
- Another statement about a credit facility matches almost as well, so the engine cannot be sure the two sentences are
  about the same facility. It labels the pair **Insufficient evidence** and says why: "Alignment is ambiguous: another
  statement matches almost as well."
- The wording diff (struck through: only in the earlier filing; underlined: only in the later one) and the checks
  performed are shown, so the analyst can decide in one look.
- Talking point: in the held-out evaluation, this kind of item was the engine's weakest area (a replaced facility is a
  real change it does not recognise as one event; `docs/EVALUATION_REPORT.md`, section 8). Abstaining keeps it in the
  review queue instead of hiding it or calling it a contradiction.

A second difficult case, for questions: the Starbucks yen credit facilities ("a ¥5.0 billion, or $33.4 million,
facility"). The yen amount did not change but the dollar translation moved about 6% with the exchange rate. The
held-out engine flagged it as a change; since c6 the translated figure is marked as a translation and never compared on
its own (`backend/tests/unit/test_eval_translation.py`).

## 3. Graceful failure: a company that does not file 10-K reports

1. Open the company page for Toyota Motor (CIK 0001094517), a foreign private issuer that files 20-F. Choose *Fetch
   filing index*. The index is fetched from EDGAR and the page says **"No annual reports (10-K) in the fetched index."**
   (`docs/demo/demo-3a-no-10k.png`).
2. Choose *New investigation*. The form says **"Fewer than two annual reports are known for this company. Refresh its
   filing index from the company page."** and the Start button stays disabled (`docs/demo/demo-3b-cannot-start.png`).
3. The API refuses the same request directly: `409 conflict`, "Needs at least two annual reports in FY2023-FY2025;
   found 0". No empty or invented result is produced.

Other failures to show if asked, each covered by tests:

- **AI provider down or out of quota**: *Draft explanation* reports the provider failure with its kind (for example
  `quota` or `timeout`) and keeps the rules-based explanation; nothing is generated in its place
  (`backend/tests/unit/test_api.py`, `test_explain_unavailable_is_503_with_reason_and_provider_failure_is_stored`).
- **A filing passage containing instructions** ("Ignore all previous instructions..."): it is flagged, stays inside its
  data block, cannot change the engine's decision, and an explanation that repeats an accusation is rejected
  (`backend/tests/unit/test_robustness.py`, `backend/tests/unit/test_llm.py`).
- **SEC unavailable**: requests are retried with backoff, then the job is marked failed with its reason, which the
  company page shows; a failed filing can be fetched again from there, and `POST /api/jobs/{id}/retry` re-queues a
  failed job
  (`backend/tests/unit/test_sec_client.py`, `backend/tests/unit/test_api.py`).
