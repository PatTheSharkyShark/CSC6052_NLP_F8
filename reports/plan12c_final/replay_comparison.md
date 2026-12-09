# Matched Decision Contract Replay

Three previously unused 12c inputs were frozen by SHA-256 before replay. Both variants used the same pinned model and builds, 64K context, 4,096 output tokens, deterministic sampling and at most two policy retries. v2 adds deterministic summaries and uses ID-only references. No proposal triggered a hardware measurement in this replay.

| Variant | Scope | Requests | Proposals | Valid | Duplicate | Evidence rejections | Complete generations | Total prompt tokens | Total output tokens | Median request s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| v1 | first | 3 | 5 | 3/5 | 1 | 1 | 3/3 | 91984 | 3589 | 67.57 |
| v1 | all | 7 | 9 | 5/9 | 3 | 1 | 7/7 | 233638 | 6897 | 67.57 |
| v2 | first | 3 | 5 | 3/5 | 1 | 1 | 3/3 | 99718 | 3028 | 65.77 |
| v2 | all | 5 | 7 | 5/7 | 1 | 1 | 5/5 | 175838 | 4174 | 65.77 |

## Per-input results

| Snapshot | Contract | Attempts | Valid/new | Actual input-token range | Rejections |
|---|---|---:|---:|---:|---|
| partial-offload | v1 | 3 | 2/4 | 21978–23118 | duplicate: 1, unknown_or_wrong_parent_evidence: 1 |
| partial-offload | v2 | 2 | 2/3 | 25447–26533 | unknown_or_omitted_evidence: 1 |
| retry | v1 | 1 | 1/1 | 23019–23019 | None |
| retry | v2 | 1 | 1/1 | 26457–26457 | None |
| long-history | v1 | 3 | 2/4 | 46987–48137 | duplicate: 2 |
| long-history | v2 | 2 | 2/3 | 47814–49587 | duplicate: 1 |

[Independent semantic rubric and errors](replay-semantics.md) · [Frozen inputs and hashes](selection.json) · [Raw responses and exact fitted inputs](replay_comparison.json)
