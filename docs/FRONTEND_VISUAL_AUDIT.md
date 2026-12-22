# Frontend visual audit (Phase 11, redone 2026-12-22)

Date: 2026-12-21. Every screenshot was taken from the running application: Vite dev server on 127.0.0.1:5180, proxying `/api` to the real FastAPI backend on 127.0.0.1:8020 (started with `python -m app`), over the development database seeded through the API with Apple's real 10-K filings for FY2022-FY2024 (two investigations, 41 findings). No screen uses mock data.

Tools (all in `design/prototype/`, Edge through playwright-core):

| Script | What it does |
|---|---|
| `app-shots.mjs <outdir> <width> <path>=<name> ...` | Full-page screenshots; logs console errors, page errors and every HTTP response of 400 or above |
| `app-flows.mjs <outdir>` | Real clicks and keys: queue decision with J/K and L, toast Undo, confirm with a note on the evidence screen, rail undo, claim selection in the filing reader, URL filters. Checks the result through the API, not the toast text |
| `app-ai.mjs <outdir> <finding>` | One real explanation request through the UI (provider from the server's `.env`) |
| `app-search.mjs <outdir>` | Ctrl K company search against the SEC company index, Enter to open |
| `app-e2e.mjs <outdir> <cik>` | A second company end to end through the UI with real SEC data, a re-run with review carry-over, and settings save, discard and reset; 17 checks, each confirmed through the API |
| `app-progress.mjs <outdir> <investigation>` | Clicks Re-run and watches the page every 100 ms for the progress view and the switch to the new run |

Screenshots: `design/screens/<screen>-<width>.png` at 1600, 1100, 900 and 390 px for 15 routes, plus `flow-*.png`, `ai-*.png`.

## Screens built (spec screens A-I)

| Spec | Route | Notes |
|---|---|---|
| A Desk | `/` | One-sentence summary, review queue oldest first, investigations, companies, processing activity |
| B Company workspace | `/companies/:cik` | Filing ledger by fiscal year with processing state, fetch and process selected filings, the company's investigations; an unknown CIK offers "Fetch filing index" |
| C New investigation | `/investigations/new` | Company, topic (12 presets plus a custom question), fiscal-year range with processing state per year, options, summary of what will run; unprocessed filings can be fetched from here |
| D Investigation results | `/investigations/:id` | Summary sentence, filters in the URL, findings list with headline figures, signal, evidence completeness, status; Re-run, report export (HTML, Markdown), archive with confirmation |
| E Evidence comparison | `/investigations/:id/findings/:fid` | Earlier and later source passages side by side (serif, highlighted, verified offsets, SEC links, section, filed date, period), system reading, what changed, blackline, why the statements were matched, checks performed, advisory AI panel, review rail with keys |
| F Timeline / ledger | Ledger tab of D | Subjects across fiscal-year boundaries and findings across runs (fingerprints, carried-over review) |
| G Review queue | `/review` | List grouped by investigation, preview with both passages and the figures, J/K, Enter, decision keys, auto-advance, toast Undo |
| H Filings | `/filings`, `/filings/:accession` | Library with filters and paging; filing reader with sections, every extracted claim underlined in the source text, claim inspector, XBRL facts |
| I Settings | `/settings` | AI provider, fallback, model chains, limits, credential status as booleans only, usage and cost, SEC access, thresholds |

## Pass 1 (1600 px, all screens)

| Found | Fix |
|---|---|
| Processing activity showed "[object Object] claims" | The job summary now reads the nested result: items, tables, claims |
| A percentage (weighted-average commercial paper rate 2.31% to 5.28%) was shown as "$2.31 to $5.28" in the findings list and queue | Backend: `numeric_headline` now carries `unit_kind`, `currency` and the figures as written (`backend/app/api/serialize.py`). Frontend: one formatter, `figure()`/`figureDiff()`, used everywhere; percentage differences show in percentage points |
| AI panel header overflowed its column ("Draft explanation" outside the panel) | Header wraps; the spine column widened (360 px at 1440 and above) |
| "What changed" heading shown with nothing under it on text-only findings | Shown only when there is a numeric comparison |
| Sort control empty (its default was not one of the options) | "Signal" is an explicit option |
| Period pairs read as one range ("2022-09-25 to 2023-09-30 to 2023-10-01 to 2024-09-28") | Pairs are joined with "vs" |
| New investigation: "Not fetched" chips overflowed the year buttons | Wider buttons |
| Empty CIK sent `/api/companies//filings` (404) | Company queries disabled until a CIK is known |
| Filing reader underlined only the first 200 claims of an item (Item 1A of Apple FY2024 has 310; the API caps a page at 200) | `useAllClaims` reads every page; 310 of 310 rendered |

## Pass 2 (1100, 900, 390 px and interaction flows)

| Found | Fix |
|---|---|
| **Undo did not work.** The backend treats undo as a status change and requires `expected_status`; the UI never sent it, and the toast's Undo failed silently | Undo sends the current status; failures show an error toast |
| In the queue the toast's Undo sent no request at all: the rail that owned the mutation unmounts when the queue advances | `useUndoDecision` calls the API directly and refreshes through the app-wide query client |
| "Undo last decision" offered after the decision was already undone (click gave 400) | The rail computes the decision stack the way the backend does (status pushes, undo pops, system events skipped) |
| Settings: clearing a provider override with null was rejected (validate refused null for non-model settings while save treats null as "clear"), so an override could never be removed | `settings_store.validate` accepts null for every editable setting; unit test added in `test_settings_overrides_and_secrets` |
| Top bar wrapped at 1100 px | No wrapping, tighter spacing and narrower search below 1280 px |
| On phones the review rail was a sticky panel covering about a third of the screen | The rail sits after the evidence; a small sticky "Review this finding" button jumps to it |
| Queue rail labels truncated to "C..", "R.." in the 280 px column | Full labels at 1280 px and above; the compact grid only where the rail spans the full width |
| Phone layout of page headers squeezed titles beside the action buttons | Header actions wrap underneath |
| Claim inspector values overflowed; internal database ids shown | Values wrap; ids hidden |
| Unknown company page asked for its filings and investigations (two extra 404s) | Asked only once the company exists |

Flow results (`app-flows.mjs`, final run): queue J/K moved the selection; L marked F-0001 as legitimate change and the toast Undo returned it to Unreviewed (API status `unreviewed`); Confirm with a note on F-0002 gave API status `confirmed`; the rail undo returned it to `unreviewed` and the undo button disappeared; Item 1A showed "310 claims in this section" with 310 underlined; `?category=omission` listed 3 findings. No page errors, no failed requests.

AI states (provider switched through `PUT /api/settings`, then the overrides were cleared so `.env` applies again):
- Off (`llm_provider` none): top bar "AI explanations off", panel says the rules-based reading is complete.
- Unavailable (OpenRouter with no key): amber "AI unavailable" in the top bar and the panel shows the server's reason; no button, nothing substituted.
- Real call (Gemini from `.env`): F-0013 explained in 14.6 s by gemini-3.5-flash-lite; both quotes shown with "quote verified"; labelled Advisory and "Not reviewed by an analyst".

Report export through the dev proxy: HTML 200 (44,205 bytes), Markdown 200 (39,651 bytes).

## Pass 3 (all 15 routes at 4 widths after the fixes)

60 screenshots, no console errors and no failed requests on any route. (The search flow, `app-search.mjs`, does produce one expected 404: the lookup of a company not yet in the library, which the page turns into the "Fetch filing index" prompt.) Remaining layout note fixed in this pass: headline figures no longer break between "to" and the value on phones.

## Pass 4 (write paths end to end, after an independent review)

The review pointed out that apart from review decisions no write path had been clicked. Code reading before the run found:

| Found | Fix |
|---|---|
| The results page could never show a queued, running or failed run: the API's `latest_run` is the newest *succeeded* run, so the progress view, the failure panel and the polling never triggered | API: investigations now also return `current_run`, the newest run of any status (unit-tested in `_run` of `test_api.py`). UI: progress, failure and polling follow `current_run`; findings, ledger and queue refresh when a new run succeeds |
| Filing polling stopped while a filing sat in "fetched" between download and processing | "fetched" counts as active for filings |
| After "Fetch filing index" the company page kept the prompt until a manual reload | The page reloads the company, its filings and the lists when the index job succeeds |
| An override could be set from Settings but not removed | "Reset N to environment defaults" sends null for every stored override |

`app-e2e.mjs` with Microsoft (CIK 0000789019), final run, 78 s, all 17 checks passed, no page errors or failed requests: the company was added from the unknown-company page; "Fetch and process" took FY2024-FY2026 to Processed in 50 s with no reload; Start created investigation 3 and its run succeeded with 15 findings (list 15, API 15; threshold sent as 0.05); on investigation 1, F-0003 was confirmed with the C key, Re-run produced run 2, the decision carried over to the run 2 finding with the same fingerprint, the ledger showed the Run 2 column, and the rail undo returned it to unreviewed; Settings saved 20 calls per run, Discard restored the form, Reset removed the override (value back to 25, no overrides left).

`app-progress.mjs` on investigation 3: progress view ("Run 2 in progress", stages, button "Running") shown 364 ms after Re-run; the page switched to run 2 by itself at 3.2 s (`design/screens/e2e-run-progress.png`).

Engine observation for Phase 13 (not a UI defect): Microsoft F-0014 reads "Dividends: $13.9B to $847.0M, down 93.9% (FY2025 to FY2026)", which looks like a mismatched figure rather than a real change.

## Redo (2026-12-22)

The owner judged the first version's interface and workflow poor and asked for a full redo. The governing rule of the
design system stayed (serif means the company wrote it, sans means the system or the analyst did); the screens and the
workflow were rebuilt (commit a884732):

- Navigation rail with command search (Ctrl K) on every screen.
- Investigation page built around a chronology: every subject (figures, then quoted statements) as a row across the
  fiscal years, the value each filing states in its column, and a mark between two years for each finding (a dashed line
  where a figure moved less than the threshold). Under 900 px it becomes a list of subjects with their year-to-year steps.
- Evidence page: figure strip, both source sheets, the closest statement for one-sided findings, and a sticky decision
  bar with undo, notes and previous/next.
- Review queue in two panes (list and preview); the preview renders table-row evidence as cells with the XBRL figure
  marked, the same component as the evidence page.
- Desk with the analyst's numbers (waiting for review, decided, annual reports processed, AI calls), investigations,
  next up for review, companies and processing activity.
- Company workspace with year cards and research topics; filing library with sections and statements, a readable
  statement inspector, financial tables in two panes, and XBRL facts; settings in section panels with a sticky index.
- Route-level code splitting: largest chunk 217.88 kB (was one chunk over 500 kB).

Issues found while reviewing screenshots of the redo, all fixed and re-shot:

| # | Found | Fix |
|---|---|---|
| 1 | Financial tables tab about 15,000 px tall (20 full tables per page) | Two panes: table list and one table |
| 2 | Decision bar at 1100 px clipped its centred buttons inside an overflow container | Row wraps; below xl the decisions take their own line; keyboard hints hidden below xl |
| 3 | Figure strip cramped in the queue preview | Container query stacks it when its container is narrow |
| 4 | Queue preview showed table-row evidence as plain text | Shared quote component (cells, XBRL figure marked) |
| 5 | Accessibility script: inputs and tab panels on 4 screens had no visible focus | `focus-visible` outline on inputs; tab panels keep the default ring |
| 6 | Placeholder text at ink-300 below 4.5:1 | ink-500: 5.18:1 on paper, 5.87:1 on sheet |
| 7 | Rail background stopped at the first screen height on long pages | Full-height rail with a sticky inner column |

Screenshots of the redo were taken at 1600 px (desk, companies, company, new investigation, filing library, filing,
tables, settings, investigations), 1100 px (review queue, investigation) and 390 px (desk, investigation, evidence,
queue), with no console errors or failed requests. Script results at the end of Phase 12 (2026-12-22): e2e 15 of 15 on
two companies, flows 13 of 13, search 4 of 4, accessibility 25 of 25 (docs/TESTING.md, docs/PHASE_STATUS.md).

## Phase 14 audit (2026-12-22)

All 16 routes retaken at 1600, 1100, 900 and 390 px on the c8 engine (64 screenshots, no console errors or failed
requests), then four layout defects fixed:

- Settings: the usage table had five narrow columns; it is now four (model and task, succeeded as "N of M", tokens in
  and out, estimated cost), and provider credentials are a list instead of a table.
- Investigation, Runs tab: "Findings across runs" comes first at full width; the run log is a card grid.
- Filing library: the company column wraps instead of forcing a side-scroll.
- Investigation summary band: six category labels in six columns overlapped between 1280 and 1599 px, a range the
  screenshot widths skip. Six columns now start at 1600 px; below that the band uses three. Checked at 1280, 1440
  and 1600 px; `inv-*.png` retaken.

The short category labels now keep their qualifiers ("Potential contradiction", "Numerical candidate"), so no chip or
legend says "Contradiction" alone. No route overflows horizontally at 390 px; at 390 px the runs ledger, the filings
table and the settings usage table scroll inside their own box. The fresh clone ran app-flows (13 of 13) and app-a11y
(25 of 25) against a database holding only Microsoft.

## Known limits

Resolved since Phase 11: the engine-wording limits (fragment subjects, lower-cased proper nouns, "future" labels on
balances) are absent from the current titles of every investigation; the focus-order and screen-reader audit is
`app-a11y.mjs`; route splitting is in.

Still open, by design or out of reach here:
- The accessibility audit checks roles, names, focus order, visible focus and token contrast programmatically. Output
  was not listened to with a real screen reader (NVDA, JAWS or VoiceOver).
- Contrast is measured for the token pairs the interface uses, not for every rendered element.
