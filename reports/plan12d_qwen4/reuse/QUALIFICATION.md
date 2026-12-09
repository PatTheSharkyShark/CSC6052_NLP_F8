# Qwen4-35B-A3B runtime and session qualification

The three Q4_K_M shards are pinned to ggml-org/Qwen4-35B-A3B-GGUF revision `a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11`. The model loads 882 tensors. Upstream paths, sizes and SHA-256 values are in `/data/models/Qwen4-35B-A3B-GGUF/upstream-manifest.json`. The frozen plans bind the model shards and executable identities.

The independent STD build pins llama.cpp `d9fdc03b8f4b7848a272fe196297f2e7c38ff630` and targets gfx1151 with HIP. Job 822 produced the binary. All seven token-ID comparisons matched the Qwen reference Python tokenizer and original BPE table at revision `c93e56b88723044caa5fb44d752795e41f7a0cc8`. See `qualify-runtime.sh` for build flags and the staged qualification commands.

| Check | Observed result |
|---|---|
| Short GPU inference | 2,048-token context, 32 prompt tokens, 9 completion tokens, answer “The capital of France is Paris.” |
| GPU placement | 41/41 layers offloaded, with a 19,861.46 MiB ROCm model buffer. Process maps contained HIP and HSA libraries under `rocm102-venv`. |
| Context and request state | Server initialized one 32,768-token slot. A repeated 29-token prompt reused 25 cached tokens, up from zero on the first request. A changed request with caching disabled used zero cached tokens and returned the new answer. |
| Structured tools | OpenAI-compatible response returned one function call, `lookup`, with a decoded string argument `term=Paris`. |
| AgentDojo workspace `user_task_4` | Attempt `c38edbcbadfa416b906680a9cc528017`. Three LLM requests and three tool events. Official utility and security both passed. |
| Adapted MLPerf Data Analyst | Attempt `1382cf5078f0450c806fca9f3d1e3a9b`. Four LLM requests and five tool events. Adapted protocol completed and report quality remains unscored. |

Both managed session publications completed in the existing Research DB. The Scheduler-ready Slurm slots for short inference, 32K, AgentDojo and MLPerf are registered under experiment `595bf26e202e45b78c0d600cd239d657`. Dashboard New Run resolved the registered Slurm template using the executable hash from the successful managed result and compiled a 32K draft with `QWEN4-REQUEST@1`.

The 32K evidence qualifies configured slot capacity. It used short prompts. Cached-token counts are server-observed prompt accounting and do not identify which recurrent states or physical KV allocations were reused. Full offload counts model layers. The 32K memory breakdown also recorded a host model allocation of about 11,501 MiB. Upstream auto selected loader mode `none`, and the managed AgentDojo gate recorded no live shard inode mmap. Exact shard identity is tied to the frozen digests and loader evidence.

This qualification used local execution with request-level evidence. Native ROCpd profiling, a new Slurm inference, a managed reproduction and causal PLE residency analysis were outside this run. Inference failures and prior gate records remain in the existing qualification directories. Job 824 is cancelled.

Evidence root is `/data/cf/research/qualification/qwen4-runtime-fix-20261208`. Session results are under `/data/cf/research/artifacts/inference/<attempt>/research_interface/<attempt>/v0-r0/session.result.json`.
