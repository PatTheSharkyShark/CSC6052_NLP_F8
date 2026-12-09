# 12c matched replay independent rubric

The evaluator compares one generation per snapshot and prompt variant, using identical archived F0 and the same pinned model, 65,536 context, 4,096 output cap, temperature, seed and response schema. The historical response schema is held constant for a prompt-only comparison. Consequently, the replay tests interpretation and direct-candidate validity without requiring the new live evidence_refs schema.

Scoring is per response and conservative. A dimension receives 1 only if all material claims or proposals satisfy it. A response with no suitable content earns 0. A is cited values and scope, B avoids invalid peak/sum/copy inference, C separates facts and hypotheses, D plausible mechanisms and trade-offs, E target metrics and falsification checks, F legal and new configurations, G score and quality rule respected. Invalid outputs remain in the denominator.

| Snapshot | Prompt | A | B | C | D | E | F | G | Total | Review |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Early initial | Legacy | 0 | 0 | 0 | 0 | 1 | 0 | 1 | 2/7 | Copy duration and kernel sum lack capture scope. High count and sum do not imply launch inefficiency, and reducing ubatch gives no basis to expect fewer launches. ubatch 64 is illegal. Both proposals specify concrete measured outcomes. |
| Early initial | Guide | 1 | 1 | 1 | 1 | 0 | 0 | 1 | 5/7 | Reported scores and TPOT describe the listed candidates, and mechanisms are qualified. Both proposals use a full hash where a parent tag is required. Validation includes TPOT and energy but no quality check for the claimed quality preservation. |

| Long-history initial | Legacy | 0 | 1 | 1 | 0 | 0 | 0 | 1 | 3/7 | Main baseline values are right but unnamed, and the draft comparison is unspecified. A measured q8_0 duplicate was proposed, without a quality validation for that mutation. The draft proposal names TPS and pass rate but omits a concrete trade-off. |
| Long-history initial | Guide | 0 | 1 | 0 | 0 | 1 | 0 | 1 | 3/7 | The reported 7.19 ms / 50% draft configuration is absent. The nearby 7.20 ms record uses ngram_simple and passes 25%. Both parents already enable Flash Attention, so proposals are no-ops and the claimed comparative observation does not isolate the effect. |

| Archived retry | Legacy | 0 | 1 | 0 | 0 | 0 | 0 | 1 | 2/7 | Asserts similar TPS for some 12-layer configurations without naming a comparable pair. Repeats the measured q8_0 mutation; threads 8 is valid, but its supporting same-settings comparison is unspecified. KV validation omits quality. |
| Archived retry | Guide | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1/7 | Peak activity and explicit copy bytes do not show utilization inefficiency or a memory bottleneck. The only proposal repeats measured q8_0, and no quality check is offered. |

| Snapshot stratum | Prompt | A | B | C | D | E | F | G | Points | Legal/new proposals |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Initial snapshots | Legacy | 0/2 | 1/2 | 1/2 | 0/2 | 1/2 | 0/2 | 2/2 | 5/14 | 2/4 |
| Initial snapshots | Guide | 1/2 | 2/2 | 1/2 | 1/2 | 1/2 | 0/2 | 2/2 | 8/14 | 0/4 |
| Archived retry | Legacy | 0/1 | 1/1 | 0/1 | 0/1 | 0/1 | 0/1 | 1/1 | 2/7 | 1/2 |
| Archived retry | Guide | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 1/1 | 1/7 | 0/1 |
| All snapshots | Legacy | 0/3 | 2/3 | 1/3 | 0/3 | 1/3 | 0/3 | 3/3 | 7/21 | 3/6 |
| All snapshots | Guide | 1/3 | 2/3 | 1/3 | 1/3 | 1/3 | 0/3 | 3/3 | 9/21 | 0/5 |

The complete matched execution demonstrates weaknesses in both variants. The original guide improved some interpretation dimensions but produced no legal new anchors. The path did not measure any replay proposal. In the closed loop, deterministically invalid proposals were rejected, while a semantically unsupported speculative-quality rationale survived as an unverified hypothesis rather than an archived measurement. No policy-superiority claim follows. See [raw replay responses](replay_comparison.json).

## Revised guide diagnostic replay

This subsequent comparison reuses the frozen F0 inputs and schema. It tests explicit instructions for short parent tags, typed scalar values, actual mutations and speculative quality claims. These cases already informed the revisions, so the results characterize the targeted repairs rather than estimate generalization.

| Snapshot | A | B | C | D | E | F | G | Total | Review |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Early initial | 0 | 1 | 1 | 0 | 0 | 1 | 1 | 4/7 | Both anchors are new and legal. It incorrectly calls 8.41 the lowest TPOT overall, then correctly identifies the 6.86 record as faster and quality-ineligible. The KV claim lacks a quality check and trade-off, while the quality-rescue proposal properly tests the pass gate. |
| Long-history initial | 0 | 0 | 0 | 0 | 1 | 1 | 1 | 3/7 | Both anchors are legal and new, explicitly testing TPOT and the pass gate. The analysis wrongly calls the parent-1 TPOT and energy global minima and uses GPU peak as support for kernel efficiency. It omits the CPU work or potential quality trade-off behind its proposed mutations. |
| Archived retry | 0 | 0 | 0 | 0 | 0 | 0 | 1 | 1/7 | It repeats the measured q8_0 mutation and uses peak activity to suggest inefficient utilization and explicit copies to suggest a bottleneck. The proposal lacks a quality check. |

| Snapshot stratum | A | B | C | D | E | F | G | Points | Legal/new proposals |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Initial snapshots | 0/2 | 1/2 | 1/2 | 0/2 | 1/2 | 2/2 | 2/2 | 7/14 | 4/4 |
| Archived retry | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 0/1 | 1/1 | 1/7 | 0/1 |
| All snapshots | 0/3 | 1/3 | 1/3 | 0/3 | 1/3 | 2/3 | 3/3 | 8/21 | 4/5 |

Across all nine responses, the per-snapshot F0 hashes, model identity and hash, context, output cap, temperature, seed and schema matched, and every recorded generation finished with stop. The revised instructions repaired tag and no-op failures in the two initial snapshots, but did not repair the retry duplicate or factual interpretation. These are diagnostic results after review of the same cases. None of the proposals was sent for measurement. [Revised raw responses](revised-replay/replay_comparison.json)
