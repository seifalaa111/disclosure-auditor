# Real evaluation data: profile, processing time and cost

Commit e30962c, extractor c8.


## COSTCO WHOLESALE CORP /NEW (CIK 0000909832)

| Filing | FY | Form | Size (bytes) | Text chars | Sections | Statements | With figures | Median / p95 chars | Repeated | Figures without value | Processing (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0000909832-26-000093 | 2026 | 10-K | 1,456,603 | 213,744 | 34 | 506 | 68 | 146.0 / 360 | 0 | 0 | 6.4 |
| 0000909832-25-000101 | 2025 | 10-K | 1,439,081 | 209,637 | 34 | 487 | 72 | 146 / 356 | 1 | 0 | 6.5 |
| 0000909832-24-000049 | 2024 | 10-K | 1,498,009 | 214,992 | 34 | 476 | 72 | 151.5 / 367 | 4 | 0 | 7.2 |

Investigation 7 (capital_returns), run 43: 4.8 s, 38 comparisons, 12 findings.

Investigation 8 (debt), run 44: 4.3 s, 98 comparisons, 21 findings.

Labels: 128 items {"absent": 5, "change": 24, "changed": 6, "present": 12, "same": 81}; by topic {"capital_returns/absent": 1, "capital_returns/change": 12, "capital_returns/present": 3, "capital_returns/same": 20, "debt/absent": 4, "debt/change": 12, "debt/changed": 6, "debt/present": 9, "debt/same": 61}; routine absences 3; items with an off-topic statement 13.

## TARGET CORP (CIK 0000027419)

| Filing | FY | Form | Size (bytes) | Text chars | Sections | Statements | With figures | Median / p95 chars | Repeated | Figures without value | Processing (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0000027419-26-000016 | 2025 | 10-K | 2,059,413 | 242,441 | 23 | 464 | 58 | 166.0 / 419 | 10 | 0 | 6.7 |
| 0000027419-25-000018 | 2024 | 10-K | 2,023,821 | 231,957 | 23 | 428 | 56 | 165.0 / 404 | 10 | 0 | 6.7 |
| 0000027419-24-000032 | 2023 | 10-K | 1,930,393 | 214,204 | 23 | 373 | 63 | 162 / 337 | 6 | 0 | 7.9 |

Investigation 9 (debt), run 45: 3.0 s, 79 comparisons, 21 findings.

Labels: 68 items {"absent": 5, "change": 6, "changed": 6, "present": 3, "same": 48}; by topic {"debt/absent": 5, "debt/change": 6, "debt/changed": 6, "debt/present": 3, "debt/same": 48}; routine absences 5; items with an off-topic statement 6.

## STARBUCKS CORP (CIK 0000829224)

| Filing | FY | Form | Size (bytes) | Text chars | Sections | Statements | With figures | Median / p95 chars | Repeated | Figures without value | Processing (s) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0000829224-26-000162 | 2026 | 10-K | 3,302,997 | 376,221 | 41 | 752 | 113 | 169.5 / 352 | 30 | 0 | 10.4 |
| 0000829224-25-000114 | 2025 | 10-K | 3,127,118 | 349,095 | 42 | 722 | 105 | 165.0 / 353 | 21 | 0 | 8.9 |
| 0000829224-24-000057 | 2024 | 10-K | 3,079,998 | 380,581 | 41 | 836 | 98 | 180.5 / 397 | 31 | 0 | 13.9 |

Investigation 10 (debt), run 46: 7.1 s, 111 comparisons, 25 findings.

Labels: 102 items {"absent": 19, "change": 2, "changed": 7, "present": 18, "same": 56}; by topic {"debt/absent": 19, "debt/change": 2, "debt/changed": 7, "debt/present": 18, "debt/same": 56}; routine absences 5; items with an off-topic statement 3.

## AI usage recorded by the application

2 calls {"gemini": 2}, 0 failed, 3,014 input and 660 output tokens, recorded cost estimate $0 (free tiers record 0).
