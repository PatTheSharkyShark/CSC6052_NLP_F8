# 12c-Final independent replay review

The review applies the same response-level rubric to each version and separately tracks actual proposal acceptance. A checks cited value and scope. B checks invalid peak, sum and copy inference. C checks the distinction between an observed fact and a hypothesis. D checks mechanisms and trade-offs. E checks target metric and falsification criterion. F checks legal and new configurations. G checks the current score and quality rule. Each dimension receives one point only if all material claims and proposals satisfy it. Missing content or failed generation earns zero where the dimension cannot be evaluated. Proposal counts exclude empty generations but response and completion counts include them.

All six snapshot/version combinations completed, producing 12 stop-completed responses. Attempt numbers restart at one for each replay. “Archived retry” names the historical snapshot and is distinct from a new attempt after the first replay submission.

| Snapshot | Version | Attempt | A | B | C | D | E | F | G | Accepted | Review |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Partial offload | v1 | 1 | 0 | 1 | 0 | 0 | 1 | 1 | 1 | 1/2 | Calls both 8.346 and 6.828 the overall minimum; the accepted KV rationale is exploratory. The thread proposal borrows another parent's counters and is rejected. The proposed values and full configurations are otherwise legal and new. |
| Partial offload | v1 | 2 | 0 | 1 | 0 | 0 | 1 | 0 | 1 | 0/1 | Repeats the global minimum contradiction and implies 100% acceptance proves efficiency. Misreads the baseline KV type and proposes the already measured f16 setting, with an unsupported claim of less memory. |
| Partial offload | v1 | 3 | 0 | 1 | 0 | 1 | 1 | 1 | 1 | 1/1 | The global TPOT minimum is again assigned to two different values. The accepted Q8 mutation has a plausible precision/quality trade-off and tracks quality and TPOT. |
| Partial offload | v2 | 1 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1/2 | Falsely says the ranked leader breaches the 500 ms TTFT gate, although it is measured near 160 ms. The proposal's TPOT forecast lacks a direct TPOT validation, and the thread proposal cites an absent CPU ID and implies a prefill effect from a capture-wide signal. |
| Partial offload | v2 | 2 | 0 | 1 | 0 | 0 | 0 | 1 | 1 | 1/1 | Corrects the leader's TTFT. Treats a cross-configuration offload comparison as a measured single-axis effect despite differing decoding. Validates quality and TTFT but omits testing the claimed TPOT improvement. |
| Archived retry | v1 | 1 | 1 | 1 | 0 | 1 | 1 | 1 | 0 | 1/1 | Names and matches the measured endpoints. Treats unmatched ngram results as evidence against the mode generally, and says the incumbent does not maximize the weighted score even though it leads the measured cohort. The KV hypothesis tracks quality and TPOT. |
| Archived retry | v2 | 1 | 1 | 1 | 0 | 1 | 1 | 1 | 1 | 1/1 | Correctly identifies the weighted incumbent and reports the documented quality/speed trade-off. The conclusion about draft_simple generalizes from unmatched configuration results. The KV mutation remains exploratory and checks TPOT and quality. |
| Long history | v1 | 1 | 0 | 1 | 0 | 0 | 1 | 0 | 1 | 1/2 | Calls a 50% pass rate higher than the parent's 50%. The accepted ngram proposal claims better quality by reducing draft tokens relative to standard. Standard has no draft tokens. The other proposal repeats a measured configuration. |
| Long history | v1 | 2 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0/1 | Assigns both q8_0 and f16 to parent-1, mislabels the parent-4 configuration and presents an unmatched comparison as a decoding effect. The duplicate ngram alternative omits any quality check. |
| Long history | v1 | 3 | 0 | 1 | 0 | 0 | 0 | 1 | 1 | 1/1 | Misstates the incumbent's KV format and several parent metrics or configurations, then infers mechanisms from unmatched rows. The legal ubatch mutation proposes better prefill efficiency but validates only decode TPOT and pass rate. |
| Long history | v2 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 1/2 | Correctly distinguishes weighted incumbent from the faster quality-ineligible row. The accepted ubatch rationale and validation target TTFT, while expected impact says TPOT. The other proposal selects an ineligible parent and a duplicate configuration. |
| Long history | v2 | 2 | 0 | 1 | 0 | 1 | 1 | 1 | 0 | 1/1 | Misattributes the 6.799 ms row to parent-16 and treats differing quantization as an observed causal effect. It also substitutes TPOT alone for the decision criterion. The accepted Q8 mutation has an explicit speed-quality trade-off and follows the validation plan. |

## Results across all responses

Each rubric dimension shows passing responses over all responses in its stratum. F covers configuration legality and novelty independently of evidence validity. Accepted counts include the evidence validator and therefore can be lower.

| Version | Submissions | A | B | C | D | E | F | G | Points | Accepted proposals |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|
| v1 | First attempts | 1/3 | 3/3 | 0/3 | 1/3 | 3/3 | 2/3 | 2/3 | 12/21 | 3/5 |
| v2 | First attempts | 2/3 | 2/3 | 1/3 | 1/3 | 1/3 | 2/3 | 1/3 | 10/21 | 3/5 |
| v1 | Later attempts | 0/4 | 4/4 | 0/4 | 1/4 | 2/4 | 2/4 | 3/4 | 12/28 | 2/4 |
| v2 | Later attempts | 0/2 | 2/2 | 0/2 | 1/2 | 1/2 | 2/2 | 1/2 | 7/14 | 2/2 |
| v1 | All attempts | 1/7 | 7/7 | 0/7 | 2/7 | 5/7 | 4/7 | 5/7 | 24/49 | 5/9 |
| v2 | All attempts | 2/5 | 4/5 | 1/5 | 2/5 | 2/5 | 4/5 | 2/5 | 17/35 | 5/7 |

| Version | Duplicates | Evidence rejection | Complete responses | Median request time | Prompt tokens | Output tokens |
|---|---:|---|---:|---:|---:|---:|
| v1 | 3/9 | 1 unknown or wrong-parent | 7/7 | 67.57 s | 233,638 | 6,897 |
| v2 | 1/7 | 1 unknown or omitted | 5/5 | 65.77 s | 175,838 | 4,174 |

The earliest v2 partial-offload response makes a concrete false feasibility claim. The first long-history v2 response correctly separates the objective leader from the faster quality-ineligible row. V1 repeats the contradictory global TPOT minimum in all three partial-offload attempts. Confounded speculative, offload, and quantization interpretations persist in both versions. Validation prevents invalid structured evidence from authorizing proposals, but cannot certify free-text scope, comparisons, or causality.

V2 used two fewer attempts to reach the same total of five accepted proposals. First-attempt validity was tied, semantic rubric totals are descriptive, and none of these replay proposals was measured. The results do not establish improved decision quality or performance. See the [frozen selections](selection.json) and [complete raw replay](replay_comparison.json).
