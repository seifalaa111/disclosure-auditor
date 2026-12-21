# UI/UX Specification

Phase 3 deliverable. Visual tokens: `DESIGN_SYSTEM.md`. Product context: `PRODUCT_DISCOVERY.md`.

## 1. Information architecture

```
Top bar: [mark] Desk | Companies | Investigations | Review queue | Filings | Settings      [Search companies  Ctrl+K]
  Desk (A)                          /
  Companies                         /companies
    Company workspace (B)           /companies/:cik
  Investigations                    /investigations
    New investigation (C)           /investigations/new?cik=
    Investigation results (D)       /investigations/:id            tabs: Findings | Ledger (F) | Disclosures | Run log
      Evidence comparison (E)       /investigations/:id/findings/:fid
  Review queue (G)                  /review
  Filings library (H)               /filings
    Filing detail                   /filings/:accession             tabs: Sections | Claims | Tables | XBRL facts
  Settings (I)                      /settings                       sections: Models and limits | Usage and cost | SEC access | Thresholds
```

Navigation is a top bar, not a sidebar: the workspace needs its full width for side-by-side documents. Breadcrumbs under the bar on deep pages (Investigations / Apple Inc. debt FY2022-FY2025 / Finding F-0012). Every page has a stable URL; filters live in the query string so a view can be shared and reloaded.

## 2. Screen inventory and wireframes

### A. Desk (dashboard)
Purpose: start or resume work. Content comes only from the API.
```
+--------------------------------------------------------------------------------------------+
| Desk                                                         [New investigation]          |
| 14 candidates await review in 3 investigations. 2 filings are processing.                  |
+-------------------------------------------+------------------------------------------------+
| Review queue (oldest first)        See all | Investigations                         See all |
| <glyph> Potential contradiction    AAPL    | Name             Company  Years   Findings Rev |
|   Term debt principal, FY2023 vs FY2024    | Debt and borrow. AAPL     22-25   9        3/9 |
|   2 days unreviewed                        | Legal matters    MSFT     21-24   4        4/4 |
| <glyph> Material disclosure change ...     |                                                |
+-------------------------------------------+------------------------------------------------+
| Recent companies                           | Processing activity (live)                     |
| Apple Inc.  AAPL  CIK 0000320193  6 10-Ks  | 12:41:07 10-K 0000320193-24-000123 parsed       |
| ...                                        | 12:40:55 claims extracted 1,214                 |
+-------------------------------------------+------------------------------------------------+
```
The sentence summary replaces KPI tiles: it states the work, with each number linking to its filtered list.

### B. Company workspace
```
| Apple Inc.                                       [New investigation]  [Fetch filings]       |
| Ticker AAPL   CIK 0000320193   SIC 3571 Electronic Computers   Fiscal year ends Sep        |
+--------------------------------------------------------------------------------------------+
| Filing ledger           FY2021      FY2022      FY2023      FY2024      FY2025      FY2026 |
| Annual report 10-K      [done]      [done]      [done]      [queued]    [-- fetch]  [fetch]|
| Quarterly 10-Q          o o o       o o o       ...                                        |
| Selected 8-K items      4.02? none  2.03 x1     ...                                        |
+--------------------------------------------------------------------------------------------+
| Topics with evidence (from processed filings)  | Investigations for this company           |
| Debt and borrowings   claims per year 41 38 .. | ...                                       |
+--------------------------------------------------------------------------------------------+
```
Fiscal years are columns because the analyst thinks in reporting periods. Each 10-K cell opens the filing; each unprocessed cell offers Fetch.

### C. New investigation
Single page with four ordered steps (a real sequence, so numbered): 1 Company, 2 Topic, 3 Fiscal years and filings, 4 Options. A summary column on the right states exactly what will run ("Fetch 2 filings, process 4, compare 3 year pairs") and the Start button. After Start, the same page becomes the progress view: one row per stage (fetch, parse, sections, XBRL, claims, index, retrieve, align, compare, verify) with state, counts and elapsed time; failures show the cause and a Retry action. Validation: at least two fiscal years; topic required; custom topic text 3-200 characters.

### D. Investigation results
```
| Debt and borrowings  Apple Inc. FY2022-FY2025                 [Re-run] [Export report]      |
| 9 findings: 0 contradiction candidates, 6 material changes, 1 numerical, 2 omissions        |
| Evidence complete for 8 of 9. Reviewed 3 of 9.                                               |
| [Findings] [Ledger] [Disclosures] [Run log]                                                  |
+--------------------------------------------------------------------------------------------+
| Filters: category v  status v  year pair v  signal v       Sort: signal v                  |
| <glyph> Material disclosure change  Term debt  FY2023 -> FY2024   $106.6B -> $97.3B  -8.7%  |
|   Possible repayment: "repaid $10.9 billion of term debt" (FY2024 10-K, Item 7)   High  [ ]  |
```
Each row shows category, subject, periods, the quoted change, the main reason, signal, evidence completeness and review status. Click opens E.

### E. Evidence comparison workspace (the signature screen)
```
| F-0012  <glyph> Material disclosure change   Term debt   Signal high (components)   Unreviewed |
+-----------------------------+--------------------------+-----------------------------+--------+
| FY2023 10-K  filed 2023-11-03| Reconciliation          | FY2024 10-K  filed 2024-11-01| Review |
| Item 8, Note 9 Debt   [SEC] | Earlier   Later   Change | Item 8, Note 9 Debt   [SEC]  |        |
|                             | 106.6B    97.3B   -9.3B  |                              | (o) Con|
|  ...context paragraph...    | Period  2023-09-30 ->    |  ...context...               | (o) Rej|
|  As of September 30, 2023,  |         2024-09-28       |  As of September 28, 2024,   | (o) Leg|
|  the Company had outstanding| Basis   principal both   |  the Company had outstanding | (o) NC |
|  fixed-rate notes ...       | Tolerance 0.05B          |  fixed-rate notes ...        | (o) Inv|
|  [$106.6 billion]           | Why matched              |  [$97.3 billion]             | Note   |
|                             |  subject 0.92 text 0.88  |                              | [    ] |
|                             | Checks performed         |                              | Save   |
|                             |  v same basis            |                              | History|
|                             |  v different periods     |                              |        |
|                             |  v repayment language    |                              |        |
+-----------------------------+--------------------------+-----------------------------+--------+
| System reading (Rules + NLI): The later filing reports lower term debt for a later period...  |
| Possible contextual reasons: repayment (quoted), maturities (quoted)                          |
+--------------------------------------------------------------------------------------------+
```
- Left and right sheets are scroll-synchronised optional (toggle), highlight the matched sentence and number spans, show one paragraph of context each side, expandable to the whole section.
- The spine answers: what changed (reconciliation), why matched (alignment components), why flagged (rule that fired), what was checked (context checks with quotes as links that scroll the right sheet).
- [SEC] opens the original document at the passage (text fragment URL) in a new tab.
- Keyboard: [ and ] previous/next finding; review shortcuts as in G.
- Under 1280px the review rail collapses into a bottom bar; under 960px the sheets become tabs (Earlier | Reconciliation | Later) with the reconciliation tab first, so numbers stay visible.

### F. Investigation ledger (timeline)
Matrix: rows are aligned subjects (claim chains), columns are fiscal years. Each cell shows a 2-line serif excerpt with key figure, or a state mark: not found (dotted), withdrawn (dashed), moved (arrow icon with section). Findings appear as glyphs on the boundary between two years; clicking opens E. A numeric strip above shows topic XBRL concepts per period (line chart with markers per reporting filing).

### G. Review queue
Split view: list (left, 420px) and preview (right). List groups by investigation, sorted oldest unreviewed first, filters for category and status. Preview shows the compact comparison (two quotes, reconciliation, reason) with decision buttons. Keyboard: J/K move, Enter open full workspace, C confirm, R reject, L legitimate change, N not comparable, I needs investigation, M add note. Each decision shows a toast with Undo (undo appends a reversal event; history is never deleted).

### H. Filings library
Table of all known filings (company, form, fiscal year, period, filed, accession, processing state, sections found, claims) with filters and pagination. Filing detail: left section list with item codes and lengths; center section text in serif with claims underlined; right claim inspector (all structured fields of the selected claim). Tabs for parsed tables (rendered with headers, units, footnotes) and XBRL facts (concept, period, value, decimals, link to span).

### I. Settings
- Models and limits: provider (None or Anthropic), model per task (explanation), max input tokens per call, max output tokens, max calls per run; status line showing whether a key is configured (never the key).
- Usage and cost: table of model usage by run, tokens in/out, estimated cost with the price table used.
- SEC access: User-Agent in use (with a warning if the default generic value is in use), rate limit, cache size, last successful call.
- Thresholds: change threshold percent, alignment threshold, NLI threshold; changing them affects new runs only (old runs keep their recorded configuration).

## 3. Key user flows

1. First run: Desk empty state "Search for a company to begin" -> Ctrl+K search -> company workspace -> Fetch filings -> New investigation -> progress -> results.
2. Review: Desk queue item -> E -> read sheets -> open SEC source -> decide with note -> toast -> next finding.
3. Re-run with new threshold: Settings -> Investigation -> Re-run -> reviews carry over by fingerprint; carried reviews are marked "carried over from run 1".
4. Export: Investigation -> Export report -> Markdown or printable HTML download.

## 4. Interaction specification

- Search: Ctrl+K or "/" focuses the global company search (combobox, results as you type after 1 character, ticker matches first, Enter opens the workspace, Esc closes).
- Filters: select menus in one row above lists; active filters shown as removable chips; "Clear filters".
- Sorting: column header click toggles ascending/descending; sort state in URL.
- Pagination: server-side, 50 per page default.
- Tabs: Radix Tabs, URL-synced.
- Contextual menus: row "More" menu (Open in SEC, Copy citation, Copy accession).
- Modals: only for irreversible actions (none in review: all review actions are reversible by a later event). Used for "Delete investigation".
- Drawers: filing details from the company ledger; new investigation on tablet.
- Tooltips: on icons, glyphs, truncated text, signal component breakdown.
- Evidence expansion: "Show more context" expands paragraphs above/below in 200ms; "Show full section" loads the section lazily.
- Confirmation: toasts after every successful mutation, with Undo where meaningful.
- Errors: inline, stated cause, retry; API offline banner across the top with retry and automatic reconnection.

## 5. Responsive rules

| Width | Layout |
|---|---|
| >= 1440 | Full workspace: sheets + spine + review rail |
| 1280-1439 | Review rail narrower (280px); spine 260px |
| 960-1279 | Review rail becomes a bottom action bar; sheets + spine |
| 640-959 (tablet) | Comparison as tabs (Reconciliation, Earlier, Later); tables keep key columns, others behind row expansion; top nav collapses into a menu button |
| < 640 (mobile) | Single column; review queue list then full-screen preview; ledger scrolls horizontally with sticky subject column |

## 6. Copy rules

Sentence case everywhere. Words that describe findings are investigative, never accusatory: "potential", "candidate", "for review". The product never says "fraud", "misstatement" or "lie". Buttons say what happens ("Start investigation", "Mark as legitimate change"), and the resulting toast uses the same verb ("Marked as legitimate change").

## 7. Prototype and critique

A static HTML prototype of screen E (the signature screen), using real Apple FY2023 and FY2024 10-K text, is at `design/prototype/index.html`. Screenshots: `design/prototype/shots/proto-e-{1600,1100,900,390}.png` (rendered with Edge via playwright-core, `node shot.mjs`).

### Critique, iteration 1 -> 2
| Problem seen in the rendered screenshot | Change made |
|---|---|
| The system reading sat below both sheets, far from the evidence and below the fold | Moved to the top of the centre column; the four columns now read company / system / company / analyst, matching the three-voice rule |
| "What actually changed" required reading both paragraphs | Added a word-level blackline of the two matched sentences (deleted words struck, inserted words underlined in the change hue) |
| Matched sentences started at different heights because of different context paragraphs | Context collapses to "Show 1 preceding paragraph" so matched sentences align horizontally |
| Sheet header wrapped the date ("2023-11-" / "03") and the source button | Two-row header: title + "SEC source", then section + filed date |
| At 900px the four columns collapsed into one-word lines | Implemented the specified responsive rules: review rail to bottom under 1280px; tabs (Reconciliation, FY2023, FY2024) under 960px with reconciliation first; nav into a menu button |

### Open items carried into Phase 11
- Blackline needs a hair space between a deleted and an inserted token ("30, 2023" and "28, 2024" touch).
- The centre column is long; "Why these were matched" and "Checks performed" become collapsible groups with a one-line summary.
- On mobile the decision buttons should be a sticky bottom bar instead of the end of the page.
- Desk, results, ledger, queue, library and settings were specified as wireframes (section 2) and are prototyped directly in the React implementation; they get the same screenshot critique in Phase 11.
