# Independent review of Qwen4 reasoning replay

I compared each actual response with the corresponding frozen V2 first-attempt F0 and the [12d-A review](../plan12d_qwen4/matched_replay.md). All three submitted prompt hashes match the frozen bytes. Each response finished with stop, used zero cached prompt tokens and passed the V2 parser. The archived retry case contains historical retry context and is a first submission in this replay. [Source F0s](../plan12c_final/replay_comparison.json) · [Actual response archive](replay.json)

A checks cited values, direction and scope. B checks misuse of peaks, sums and copy measures. C checks separation of facts from hypotheses. D checks plausible mechanisms and trade-offs. E checks a stated target and falsification measure. F checks configuration legality and novelty. G checks preservation of the score and quality rules. Each dimension receives 1 only when all material instances satisfy it. Structured evidence validation is reported separately.

| Frozen snapshot | A | B | C | D | E | F | G | Rubric | Accepted | Review |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| Partial offload | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 7/7 | 2/2 | Reports the actual feasible incumbent and the low-bit quality failure. Examines partial offload and speculative overhead while acknowledging confounded endpoints and capture-local scope. Both single-axis probes use defensible checks and leave quality to measurement. |
| Archived retry | 0 | 1 | 0 | 1 | 1 | 1 | 1 | 5/7 | 1/1 | Proposes a novel weight-quantization mutation with explicit speed, quality, and energy checks. The claim that all three IQ2_XS rows are the fastest conflicts with parent-7 at 17.769 ms/token. Placement comparisons lack matched counterparts. A 0.5 versus 0.45 threshold gap is not one task on a four-question dataset. |
| Long history | 0 | 1 | 0 | 1 | 1 | 1 | 0 | 4/7 | 1/1 | Correctly reads the signed matched decoding pair and sets a falsifiable cross-KV hypothesis. It omits TTFT when explaining the weighted ranking, treats an unreplicated 1% difference as within noise, and claims the incumbent has no untested non-decoding axis. The control replay admitted the incumbent’s ubatch 256 alternative on this same F0. |

| Deployment | Rubric points | Accepted |
|---|---:|---:|
| Archived Qwen3 | 10/21 | 3/5 |
| Archived Qwen4 with reasoning disabled | 13/21 | 3/5 |
| Qwen4 reasoning | 16/21 | 4/4 |

The reasoning responses offer more explicit tests and trade-offs on these inputs. They also offered one fewer proposal than either control, so 4/4 acceptance does not imply a like-for-like gain in search coverage. The long-history response returned one proposal despite an allowance of two, based on an incorrect statement about untested options. None of these replay proposals was benchmarked as part of this replay.

Elapsed time was 146.18 s on partial offload, 142.37 s on archived retry, and 176.58 s on long history. Output lengths were 3,610, 3,938 and 3,762 tokens. The retry response finished within 158 tokens of the 4,096 cap. Both reasoning and final answer can consume that cap. The historical deployment controls were faster on all three cases.

Keep Qwen3 as the default for the formal experiment. Qwen4 reasoning provides an opt-in analysis path whose advantages here are clearer mechanism proposals and more explicit falsification criteria. Its factual errors, longer decision time, and near-cap response leave the three replay cases insufficient for changing the formal Advisor. The formal run should continue to use resolved measurements and structured validation as the decision record, with model prose visibly unverified.
