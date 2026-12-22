# Design System - "Workpaper"

Phase 3 deliverable. Research inputs: Anthropic `frontend-design` skill (installed at `.claude/skills/frontend-design/`, Apache-2.0, read in full), shadcn/ui and Radix Primitives (component approach: own the components, compose accessible Radix primitives), Tailwind CSS v4 (CSS-first `@theme` tokens), Lucide (single icon set), and the bundled data-visualization method (palette validated with its script, results below).

## 1. Art direction

The product is an analyst's audit workpaper for SEC disclosures. Its vernacular comes from that world: ledger paper with ruled lines, filing excerpts set like printed documents, the comparison "blackline" that lawyers and auditors use to compare versions, and the reviewer's tick marks.

One governing rule makes the identity and carries information at the same time:

> **If it is set in serif, the company wrote it. If it is set in sans, the system or the analyst wrote it.**

Source evidence is always a white "sheet" with serif text. The system's interpretation is always sans, marked with a verdigris rule and labelled "System reading". Analyst decisions are always solid navy ink marks. These three voices never share a treatment.

Boldness is spent in two places. The investigation page is a chronology: every subject as a row across the fiscal years, each filing's value in its column and a mark between two years for each finding (redesign of 2026-12-22). The evidence workspace keeps the two sheets with the figure strip between them. Everything else is quiet, dense and ruled.

Checked against the frontend-design skill's list of generated-design defaults:
- Not cream + serif display + terracotta: background is cool ledger green-grey; serif is used for source text only, never as display type; there is no terracotta.
- Not near-black + acid accent: the dark tone is navy ink, used for the top bar and text, never as a page background.
- Not the broadsheet hairline look everywhere: rules appear where a ledger would have them (tables, reconciliation), panels have 6px radius, sheets 2px.
- Not the SaaS card kit: the dashboard is a work desk of lists and tables, not identical cards; no gradient washes; no universal shadow.
- No tracked all-caps eyebrows, no middle-dot meta strings (metadata is laid out in labelled definition lists), no arrows appended to buttons. Monospace is used only for identifiers (accession numbers, CIK, XBRL concept names), which is information, not decoration.

## 2. Color

### Neutrals (ink and paper)
| Token | Hex | Use |
|---|---|---|
| `--ink-950` | #0F1B2A | Top bar, primary text |
| `--ink-800` | #22324A | Headings on paper, analyst marks |
| `--ink-600` | #4A5A70 | Secondary text (7.03:1 on sheet, 6.16:1 on paper) |
| `--ink-500` | #5A697E | Tertiary text, icons (5.59:1 on sheet, 4.90:1 on paper, 4.55:1 on verdigris-100) |
| `--ink-300` | #A7B2C0 | Disabled, placeholder strokes |
| `--rule` | #D3DCD6 | Ledger rules, table lines |
| `--rule-strong` | #B7C4BC | Section dividers |
| `--paper` | #EDF1EE | Application background (ledger green-grey) |
| `--paper-2` | #F5F8F6 | Panels on paper, table header band |
| `--sheet` | #FFFFFF | Source document sheets, inputs |

### Accent (the system's voice and interactive elements)
| Token | Hex | Use |
|---|---|---|
| `--verdigris-700` | #165753 | Pressed, text links (8.33:1 on sheet, 7.30:1 on paper) |
| `--verdigris-600` | #1D6B66 | Primary buttons (white text 6.27:1), focus ring, "System reading" rule |
| `--verdigris-100` | #DCEBE8 | Selected row, system annotation background |

### Finding categories (validated, all pairs, light surface: lightness, chroma, CVD and normal-vision checks pass)
| Category | Mark hex | Text hex | Glyph |
|---|---|---|---|
| Potential contradiction | #B23A2E | #9A2F25 | filled diamond |
| Material disclosure change | #2F64B5 | #2A5899 | filled triangle |
| Numerical inconsistency candidate | #C98A16 | #7F5600 | filled square |
| Omission or withdrawal | ink-600 | ink-600 | hollow square, dashed |
| Not comparable | ink-500 | ink-500 | hollow circle with slash |
| Insufficient evidence | ink-500 | ink-500 | dotted circle |

A violet fourth hue for omission was tried and rejected by the validator (violet vs blue normal-vision delta E 9.9 to 12.9, CVD 2.5 to 4.1). Omission is conceptually an absence, so it uses neutral ink with a dashed glyph. Category is never shown by color alone: glyph plus label always.

### Review status (always icon + label)
| Status | Treatment |
|---|---|
| Unreviewed (system candidate) | Hollow ring, ink-500, label "Unreviewed" |
| Confirmed | Solid navy ink stamp with check, "Confirmed by analyst" |
| Rejected | Ink-500 with strike glyph, "Rejected" |
| Legitimate change | #2A7148 with check-circle, "Legitimate change" |
| Not comparable | Ink-500 with slash, "Not comparable" |
| Needs investigation | #925700 with flag, "Needs investigation" |

### Feedback
Success #2A7148, warning #925700, error #B3261E, info verdigris-600. Measured contrast (WCAG 2.x formula, script run 2026-12-21): every text token is at least 4.5:1 on sheet, paper and paper-2; category text colors 6.2-7.5:1 on paper; ink-950 15.2:1 on paper. An earlier ink-500 (#66758A, 4.11:1 on paper), success (#2E7D4F, 4.42:1) and warning (#A66300, 4.18:1) failed on paper and were darkened.

Light theme only in this release (the analysts' environment is a lit office desk; a dark theme would need its own validated steps and is listed as a future improvement).

## 3. Typography

| Role | Family | Why |
|---|---|---|
| UI, headings, system and analyst text | Public Sans (variable, self-hosted) | Neutral, highly legible grotesque from the U.S. Web Design System, the visual language of federal documents; has tabular figures |
| Source evidence (filing text) | Source Serif 4 (variable, optical sizes) | Reads like a printed filing; distinct from the UI sans at a glance |
| Identifiers only | IBM Plex Mono | Accession numbers, CIK, XBRL concepts; disambiguates 0/O and 1/l |

Scale (rem, base 16px, ratio about 1.2, UI is dense so body is 14px):
| Token | Size / line-height | Weight | Use |
|---|---|---|---|
| `display` | 28/34 | 600 | Company name in workspace header only |
| `h1` | 22/28 | 600 | Page titles |
| `h2` | 17/24 | 600 | Section titles |
| `h3` | 14/20 | 650 | Panel titles |
| `body` | 14/21 | 400 | UI text |
| `small` | 12.5/18 | 450 | Metadata values, table secondary |
| `micro` | 11.5/16 | 500 | Axis labels, field labels (sentence case, never all caps) |
| `evidence` | 16/27 serif | 400 | Source passages (max 72ch) |
| `evidence-compact` | 14.5/24 serif | 400 | Passages in lists |
| `figure` | 14/20 tabular | 550 | Numbers in tables and reconciliation |

All numbers use `font-variant-numeric: tabular-nums lining-nums` and are right-aligned in columns. Negative values show a minus sign (U+2212) in the system's voice; source text keeps the company's parentheses.

## 4. Spacing, grid, radius, elevation

- Spacing scale (px): 2, 4, 6, 8, 12, 16, 20, 24, 32, 40, 56. Components use 8/12/16; page gutters 24 (desktop), 16 (tablet), 12 (mobile).
- Grid: 12 columns, max content width 1520px, desktop gutter 24. Comparison workspace uses a 3-zone layout: sheet / spine (280px) / sheet, with the review rail (320px) collapsible.
- Radius: sheets 2px (paper), controls 4px, panels and popovers 6px, pills 999px only for status chips. No other values.
- Elevation: none by default (rules separate). `--shadow-pop` (0 8px 24px rgba(15,27,42,.14), 0 1px 2px rgba(15,27,42,.10)) for popovers, menus, drawers and dialogs only. Sheets get a 1px `--rule` border and a 0 1px 0 rgba(15,27,42,.05) baseline.

## 5. Icons

Lucide only, 16px in dense UI and 18px in the top bar, 1.75 stroke, always paired with a text label or an aria-label and tooltip. Icons appear only where they name an action or a state; no decorative icons in headings.

## 6. Components

All interactive components are built on Radix primitives (focus management, keyboard, ARIA) and styled with tokens. Location: `frontend/src/components/ui/`.

- **Button**: `primary` (verdigris-600 fill, white text), `secondary` (sheet fill, rule-strong border, ink-800 text), `ghost` (no border, ink-600), `danger` (error text, outlined), `decision` (review buttons: outlined with the status glyph; selected state filled). Sizes 28/32/36px. Loading state keeps width and shows a spinner plus the in-progress verb ("Starting...").
- **Form**: text input, search input (with Ctrl+K hint), select (Radix Select), year-range picker (segmented year strip), checkbox, radio group, switch, textarea. Labels above fields in `micro`; help text below in ink-500; error text in error color with an icon; invalid fields get a 2px error left border.
- **Data table**: ruled rows (1px rule), 36px row height (compact 30px), sticky header on paper-2, numeric columns right-aligned tabular, sortable headers with an explicit sort indicator, row hover in paper-2, selected row verdigris-100, keyboard row navigation, pagination footer (page size, range "1-50 of 214", previous/next).
- **Badges**: category tag (glyph + label, text color from the category table, 1px border in mark color at 40 percent), status chip (pill, icon + label), form-type tag (mono, "10-K"), processing chip (queued / running with progress / done / failed).
- **Evidence sheet**: white, 2px radius, header strip with filing identity (form, fiscal year, filing date, section) and the document link; serif body; highlighted sentence on `#FFF3C4` with a 2px #C98A16 underline for numbers; context paragraphs before and after in ink-600, collapsible.
- **System reading**: paper-2 background, 3px verdigris-600 left rule, label "System reading" with a small chip saying which engine produced it ("Rules", "Rules + NLI", or "Rules + LLM").
- **Reconciliation strip**: ruled table of value pairs: earlier, later, change, change percent, tolerance, basis, period, with a verdict cell.
- **Disclosure ledger** (timeline): matrix of subjects (rows) by fiscal year (columns); each cell is a compact serif excerpt or a state mark (present, changed, withdrawn, not found).
- **Modal / dialog**: Radix Dialog, 480-640px, used only for confirmation of destructive or irreversible actions.
- **Drawer**: Radix Dialog as a right sheet (480px), used for filing details and new-investigation configuration on smaller screens.
- **Toast**: bottom-right, ink-950 background, white text, 4s, with an action when undo is possible ("Marked as confirmed. Undo").
- **Tooltip**: Radix Tooltip, ink-950, 12.5px, 300ms delay.
- **Tabs**: underline tabs (2px verdigris bar), keyboard arrows.
- **Empty states**: one sentence of what is missing, one primary action ("No filings processed for this company yet. Fetch filings").
- **Loading states**: skeleton rows matching the final layout for tables and sheets; stage progress list for jobs (stage name, state, elapsed time).
- **Error states**: inline panel with what failed, the cause in plain words, and a retry action; never a raw stack trace (technical detail behind "Show details").

## 7. Motion

- Durations 120ms (state), 200ms (panel expand), 260ms (drawer). Easing cubic-bezier(.2,.7,.2,1).
- Motion only answers an action: evidence expansion, drawer open, review status change (stamp fades in at 120ms), job stage progress. No entrance animations on page load except the progress of a running investigation.
- `prefers-reduced-motion: reduce` sets all durations to 0 and disables progress shimmer.

## 8. Data visualization

- Numeric series chart (concept values over periods, comparison workspace and filing facts): one axis, 2px line, 8px markers, each marker labelled by the filing that reported it on hover; same-period restated values shown as two markers on one x position joined by a vertical rule; recessive grid; table view toggle. Colors from the category table only when encoding a finding; otherwise ink-600 line.
- Disclosure ledger cells use glyphs from the category table.
- No pie charts, no dual axes, no decorative "big number" tiles.

## 9. Accessibility

WCAG 2.2 AA: text contrast at least 4.5:1 (all text tokens above are verified; placeholders use ink-500, 5.18:1 on paper and 5.87:1 on sheet), focus ring 2px verdigris-600 with 2px offset on every interactive element (form fields: 1px offset, shown on keyboard focus through `focus-visible`), checked on 14 screens by `design/prototype/app-a11y.mjs`, full keyboard operation (review queue shortcuts: J/K move, C confirm, R reject, L legitimate change, N not comparable, I needs investigation, M note), skip link to main content, landmarks, `aria-live` region for job progress and toasts, minimum hit target 28px desktop and 40px touch.

