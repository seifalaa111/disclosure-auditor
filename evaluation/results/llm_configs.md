# LLM configurations for the optional explanation

Commit e30962c, prompt p2, 8 findings, real API calls. Kept means the answer passed the product's validation (schema, verbatim quotes, no accusatory language).

| Provider | Models | Calls | Kept | Rejected by validation | Provider failures | Advisory category = engine | Median latency | Max latency |
|---|---|---|---|---|---|---|---|---|
| gemini | gemini-3.5-flash-lite, gemini-flash-lite-latest | 8 | 7 | 1 | 0  | 7 of 7 | 7640.5 ms | 11796 ms |
| groq | openai/gpt-oss-20b | 8 | 8 | 0 | 0  | 8 of 8 | 717.5 ms | 7842 ms |

## Per finding

| Finding | Engine category | gemini | groq |
|---|---|---|---|
| 802 | material_change | kept, material_change, 11796 ms | kept, material_change, 718 ms |
| 835 | numerical_inconsistency | kept, numerical_inconsistency, 5858 ms | kept, numerical_inconsistency, 766 ms |
| 856 | material_change | rejected: asserts misconduct, which the product never does: 'indication of wrongdoing'; accusatory l | kept, material_change, 717 ms |
| 803 | material_change | kept, material_change, 7577 ms | kept, material_change, 500 ms |
| 836 | numerical_inconsistency | kept, numerical_inconsistency, 7328 ms | kept, numerical_inconsistency, 688 ms |
| 857 | material_change | kept, material_change, 7968 ms | kept, material_change, 625 ms |
| 804 | material_change | kept, material_change, 8422 ms | kept, material_change, 3968 ms |
| 837 | numerical_inconsistency | kept, numerical_inconsistency, 7704 ms | kept, numerical_inconsistency, 7842 ms |
