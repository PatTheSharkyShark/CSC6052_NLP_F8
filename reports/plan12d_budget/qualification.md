# Budget qualification receipts

Baseline reuses prior receipts on the same frozen inputs. Long capacity probes use separate synthetic padding and are excluded from semantic comparisons.

| Profile | F0 | Input | Reasoning* | Final* | Finish | Valid proposals | Seconds |
|---|---|---:|---:|---:|---|---:|---:|
| Baseline | partial-offload | 25479 | 2048 | 1560 | stop | 2/2 | 146.18 |
| Baseline | retry | 26489 | 2048 | 1888 | stop | 1/1 | 142.37 |
| Baseline | long-history | 47856 | 2048 | 1712 | stop | 1/1 | 176.58 |
| Extended-2X | partial-offload | 25479 | 3879 | 2152 | stop | 2/2 | 216.82 |
| Extended-2X | retry | 26489 | 4096 | 1597 | stop | 0/1 | 193.23 |
| Extended-2X | long-history | 47856 | 4096 | 2827 | stop | 2/2 | 276.69 |
| Extended-3X | partial-offload | 25479 | 3879 | 2152 | stop | 2/2 | 215.78 |
| Extended-3X | retry | 26489 | 6144 | 1892 | stop | 1/1 | 261.84 |
| Extended-3X | long-history | 47856 | 6144 | 2360 | stop | 2/2 | 327.42 |

*Reasoning and final counts retokenize extracted text. Provider usage and all generations are retained in the raw receipts.

Semantic review and profile selection are separate from execution and proposal validity.
