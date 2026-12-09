# 12c Configuration Impact Report

Each comparison is branch-local and changes one axis. Matching comparison partitions and metric signatures are required. The records include endpoints, units, measured values and child-minus-parent deltas.

| Policy | Axis | Comparable pairs |
|---|---|---:|
| llm_guided_search | batch_size | 1 |
| llm_guided_search | decoding | 14 |
| llm_guided_search | kv_cache_precision | 10 |
| llm_guided_search | quantization | 15 |
| heuristic_local_search | batch_size | 1 |
| heuristic_local_search | decoding | 16 |
| heuristic_local_search | kv_cache_precision | 10 |
| heuristic_local_search | quantization | 16 |

These are descriptive smoke observations. Shared seeds can recur across branches and candidates can recur across pairs. One repeat supplies no repeat variance estimate. No GPU or CPU phase attribution was inferred.

[Full pairs and run references](configuration_impact_pairs.json)
