# 11a · Configuration Matrix & Provenance

Status: proposed registry specification. Keep existing 108×27 map and eight searched axes. Values below are logical fields, not a replacement for 09; resolve exact enumerations, effective CLI flags and conditional rules from the pinned repository configuration. The reported 1,728 legal configurations are a snapshot, not a fixed requirement.

| ID | Class | Axis / field | Planned values or recorded content | Count / rule | Dashboard display |
|---|---|---|---|---|---|
| C01 | Search M | CPU threads | Exact three pinned values | 3 | Requested/effective, CPU affinity if known |
| C02 | Search M | batch | Exact three pinned values | 3 | Logical batch, tokens |
| C03 | Search M | ubatch | Exact three pinned values | 3 | Physical microbatch; ≤ batch |
| C04 | Search M | GPU layers | Two pinned layer counts/modes | 2 | Actual target/draft placement; no silent fallback |
| C05 | Search M | Flash Attention | Two pinned options | 2 | Requested/effective; backend/model constraints |
| C06 | Search N | Weight quantization | Three pinned exact artifacts/formats | 3 | GGUF hash, effective tensor-type mix if available |
| C07 | Search N | Decoding | standard / ngram_simple / draft_simple (plan 10 terminology; resolve actual names) | 3 | Active mode, fallback state, conditional options |
| C08 | Search N | KV precision | Three pinned KV options; record exact K and V separately | 3 | KV type K/V, constraints with FA and backend |
| C09 | Static environment | Device / backend | AMD ROCm primary; CUDA separate environment | Locked | GPU ID, driver, ROCm version, backend |
| C10 | Static environment | Runtime / build | llama.cpp executable path/version/hash, build flags, loaded libraries where captured | Locked | Binary/build fingerprint |
| C11 | Static model | Target model | Pinned Qwen3.5-2B variant family | Locked model revision, C06 varies artifact | Model revision, GGUF SHA, tokenizer hash |
| C12 | Static model | Draft model | Pinned Qwen3.5-0.8B Q4_K_M | Locked; active only in draft mode | Hash, memory/placement if observed |
| C13 | Static protocol | Context capacity | 32768 | Locked | Requested vs allocated/effective |
| C14 | Static protocol | Workload inputs | Pinned input/task IDs, actual token lengths after template | Locked | Length histogram and task selection |
| C15 | Static protocol | Max output tokens | 256 | Locked; actual generated count can be shorter | Limit vs actual distribution, EOS |
| C16 | Static protocol | Dataset / scoring | MLPerf-derived; fixed dev/held-out IDs; scorer version; 39 dev tasks per plan 10 | Locked; verify actual manifest | Pass count/total, category, split; held-out protected |
| C17 | Static protocol | Sampling/template | Existing greedy/sampler/seed, template and tokenization | Locked | Actual resolved sampling configuration |
| C18 | Static protocol | Concurrency/cache/warm state | Existing concurrency, reuse policy, cache state, process start, warmup | Locked where prescribed | Separate warm/cold and request identity |
| C19 | Static protocol | Speculative sub-parameters | Actual draft/ngram window, thresholds, draft token cap, draft placement | Locked unless separately approved | Conditional; n/a for standard |
| C20 | Static protocol | Other runtime options | mmap/mlock, graph settings, NUMA/affinity, KV offload, etc. if exposed | Record only; not new search axes | Requested/effective, unavailable where not exposed |
| C21 | Static protocol | Clean measurement | Existing profile: 2 warmups, 5 measured runs formal; smoke separate | Locked by profile | Repetition IDs, count, failures |
| C22 | Static protocol | Diagnostic measurement | Selected per-round candidates, existing formal 3 independent repeats | Locked by profile | Collector capabilities and actual capture coverage |
| C23 | Static protocol | Package energy / confirmation | Existing plan-10 policy, sampling domain, configured repeats; held-out confirmation profile | Locked | Comparable domain, confirmation distinct |
| C24 | Search control | Strategy & seeds | LLM / Basic, same seed selector/snapshot, 2-anchor expansion if current, actual budget/stop | Not inference knobs | Branch, round, parent, origin, stop; [Round-to-Round Graph](11c_round_transition_graph.md) |
| C25 | Observed | Runtime placement & kernel paths | Actual CPU/GPU layers, kernel names/families, actual FA/spec activation | Output evidence, not input knob | Requested vs effective; confidence/source |
| C26 | Observed | Environment state | Clock/power/temp, memory pressure, background workload evidence | Output evidence, not knob | Context tags, drift alerts, comparability |
| C27 | Observed | Candidate outcome | status, no-trace speed, quality, trace coverage, package energy | Output | Tested/failed/unsupported/unknown, rank from analyzer |

M=3×3×3×2×2=108; N=3×3×3=27 (assuming current 09 enumerations match these cardinalities). Do not silently adjust cardinalities if they differ: regenerate from resolved plan and flag discrepancy. Separate workload suites or runtime/device comparisons remain separate experiments and never mutate the search protocol. Future axes are versioned additions requiring explicit scope approval.

Map heatmap switch: pass count/rate, median TPOT, decode TPS, J/100 tokens, TTFT, comparable peak memory, trace coverage, repetition spread, state. A legal but unmeasured cell is not zero and must remain visually distinct from illegal/failed. For mixed metrics, use single metric per heatmap and explicit units; no aggregate score contradicting lexicographic rank. Hover/click exposes the exact resolved settings and raw evidence.

Round graph cross-link: select a measured candidate node to highlight its exact map cell using branch/experiment identity plus canonical configuration ID; select a map cell to jump to its recorded round(s). Do not merge independent runs merely because configuration hashes match. See [11c](11c_round_transition_graph.md).
