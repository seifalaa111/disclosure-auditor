# Frontend visual audit (Phase 11)

Date: 2026-12-21. Every screenshot was taken from the running application: Vite dev server on 127.0.0.1:5180, proxying `/api` to the real FastAPI backend on 127.0.0.1:8020 (started with `python -m app`), over the development database seeded through the API with Apple's real 10-K filings for FY2022-FY2024 (two investigations, 41 findings). No screen uses mock data.

Tools (all in `design/prototype/`, Edge through playwright-core):

| Script | What it does |
|---|---|
| `app-shots.mjs <outdir> <width> <path>=<name> ...` | Full-page screenshots; logs console errors, page errors and every HTTP response of 400 or above |
| `app-flows.mjs <outdir>` | Real clicks and keys: queue decision with J/K and L, toast Undo, confirm with a note on the evidence screen, rail undo, claim selection in the filing reader, URL filters. Checks the result through the API, not the toast text |
| `app-ai.mjs <outdir> <finding>` | One real explanation request through the UI (provider from the server's `.env`) |
| `app-search.mjs <outdir>` | Ctrl K company search against the SEC company index, Enter to open |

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

60 screenshots, no console errors and no failed requests on any route (the one expected 404 is the lookup of a company not yet in the library, which the page turns into the "Fetch filing index" prompt). Remaining layout note fixed in this pass: headline figures no longer break between "to" and the value on phones.

## Known limits (not fixed in Phase 11)

- Engine wording, visible in the UI: some text-claim subjects are fragments ("which generally", "based on level 2 inputs"); titles lower-case proper nouns ("apple's motion"); some balance-sheet statements get a "future (FY2023)" period label while their numeric comparison uses instants. These come from extraction and alignment and belong to Phase 12/13 evaluation.
- Keyboard: decision keys, J/K, Enter, M, Ctrl K and "/" were exercised; a full focus-order and screen-reader audit is Phase 14.
- The main JavaScript chunk is over 500 kB minified (no route splitting yet).
- Adding a second company end to end through the UI (fetch index, fetch and process filings, run) was not done in Phase 11; the search and the "Fetch filing index" prompt were checked. Planned for Phase 12.
