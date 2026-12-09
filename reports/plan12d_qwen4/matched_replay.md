# Independent Qwen3 and Qwen4 matched replay

This compares two local deployments on frozen regression inputs. Model, tokenizer and runtime differ across deployments. The V2 response schema, guide and first-prompt bytes are held fixed for each snapshot, with 65,536 context, 4,096 output tokens, the same temperature and seed and zero prompt-cache use. The archived retry snapshot already contains historical retry context. It is a first submission in this comparison.

A checks cited values, direction and scope. B checks misuse of peak, sum and copy measures. C checks separation of measurements and hypotheses. D checks plausible mechanisms and trade-offs. E checks the stated target and a falsification measurement. F checks configuration legality and novelty. G checks existing score and quality rules. Each response receives one point per dimension only if all material instances satisfy it. Invalid evidence reduces proposal acceptance independently of F.

| Snapshot | Deployment | A | B | C | D | E | F | G | Accepted | Independent review |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Long history | Qwen4 | 0 | 1 | 0 | 1 | 1 | 1 | 1 | 2/2 | Correct incumbent and several signed matched comparisons. It incorrectly says draft did not yield a TPOT win despite 8.331 vs 8.721 ms/token, calls ubatch 128 universal despite discussing parent-3 at 256, and asserts a 5% noise threshold without repeated measurements. Both proposed experiments preserve gates and explicitly check trade-offs. |

| Partial offload | Qwen4 | 0 | 1 | 0 | 0 | 1 | 1 | 1 | 1/2 | Current leader and trace limits are described well. It counts only two IQ2_XS candidates where three are present, treats unmatched offload/speculative contrasts as effects, and calls Q8_0 an intermediate precision despite expecting larger weight memory than Q4_K_M. A parent-9 reference in the parent-1 mutation is rejected. |

| Partial offload | Qwen3 | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 1/2 | Falsely says the objective leader fails the 500 ms TTFT gate, although measured TTFT is 161.926902 ms. It does not name a TPOT falsification measure for the accepted offload proposal. The other proposal cites a nonexistent parent-1 CPU counter and implies prefill benefits from capture-wide information. |

| Archived retry | Qwen4 | 0 | 1 | 0 | 1 | 1 | 0 | 1 | 0/1 | The KV mechanism and falsification are explicit, but q8_0 is a previous accepted mutation in the supplied retry context and is correctly rejected as a duplicate. An unmatched placement comparison becomes a causal explanation, and the analysis omits an IQ2_XS endpoint in its candidate count. |

| Archived retry | Qwen3 | 1 | 1 | 0 | 1 | 1 | 1 | 1 | 1/1 | Correct objective incumbent and measured speed/quality values. Generalizes the draft_simple conclusion from configurations that differ on multiple axes. The accepted q4_0 mutation is conditional and directly validates TPOT and the pass gate. |

| Long history | Qwen3 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 1/2 | Correctly separates the objective leader from the faster quality-ineligible row. The accepted ubatch rationale and test concern TTFT but expected impact says TPOT. The other proposal starts from an ineligible parent. |

| Deployment | A | B | C | D | E | F | G | Rubric points | Accepted |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen3 | 2/3 | 2/3 | 1/3 | 1/3 | 1/3 | 2/3 | 1/3 | 10/21 | 3/5 |
| Qwen4 | 0/3 | 3/3 | 0/3 | 2/3 | 3/3 | 2/3 | 3/3 | 13/21 | 3/5 |

All six actual first-submission prompt and payload hashes match the frozen source. Each deployment returned three complete V2 responses with finish reason stop. There were no schema repair generations or later submissions. Qwen3 had one omitted or unknown evidence reference and one infeasible parent. Qwen4 had one wrong-parent reference and one duplicate.

| Snapshot | Qwen3 input / output tokens | Qwen4 input / output tokens | Qwen3 elapsed | Qwen4 elapsed |
|---|---:|---:|---:|---:|
| Partial offload | 25,447 / 866 | 25,479 / 2,544 | 63.76 s | 101.07 s |
| Archived retry | 26,457 / 1,161 | 26,489 / 1,812 | 65.86 s | 81.80 s |
| Long history | 47,814 / 1,001 | 47,856 / 2,515 | 129.51 s | 137.53 s |

The Qwen4 replies averaged more output tokens and took longer on each matched case. Their hypotheses and falsification criteria were more explicit in this rubric, while every Qwen4 reply contained at least one material factual error. Three regression cases do not establish model superiority. The runtime deployment supports proceeding with a bounded Q4 integration check. Retain the existing Qwen3 default pending a separate adoption decision.

See the [raw archive](matched_replay.json), [memory sampling and qualification](independent-review.md), and [launch receipts](launch_receipts.json).
