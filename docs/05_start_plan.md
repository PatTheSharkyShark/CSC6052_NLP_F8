# 05 — AMD-first Working / Start Plan

## Working rule

**One machine must prove the whole pipeline first:** AMD Ryzen AI Max+ 395 → Qwen3.5-2B → llama.cpp → MLPerf Mobile workload → metrics → trade-off → candidate feedback. Intel and Mac are interface targets, **not dependencies**.

## First seven working days: acceptance-first

| Day | Goal | Tasks | Done when |
|---|---|---|---|
| **D1** | Freeze environment | Record AMD CPU/GPU/RAM, Linux/ROCm/driver, compiler, llama.cpp commit; verify model GGUF can load | `probe.json` and one generated text sample |
| **D2** | Reproducible baseline | Run `llama-bench` on Q4/Q8 at fixed prompt/decode lengths; record 2 warmup + 5 measured | Comparable native timing JSONL with model/config hashes |
| **D3** | MLPerf dataset input | Pin Mobile v6.0 TinyMMLU + IFEval source/revision; write `DatasetProvider`; preserve task-native scorer | Same task IDs, prompt format and references on two repeat runs |
| **D4** | Single-run pipeline | Implement `ExperimentSpec`, `RunSpec`, `Runner`, `RuntimeAdapter`, immutable output | `bench run` creates manifest, outputs, timings and status |
| **D5** | Comparison / archive | Add selected quantization/context candidates; normalize metrics; run evaluators | Automated `tradeoffs.csv` and a best-feasible selection |
| **D6** | Close feedback loop | Bounded legal config generator; optional local Qwen3-8B JSON feedback; stop advisor for measured runs | `candidate → run → score → next candidate` for 3–5 iterations |
| **D7** | Demo / reproducibility | Fresh repeat of baseline and best config; summarize caveats | Terminal shows before/after TPS, quality gate, candidate/provenance |

Do **not** wait for deep profiling, second runtime or 2-bit model before reaching D7.

## Weeks 2–4

| Week | Goal | Required experiments | Output |
|---|---|---|---|
| **Week 2** | Correctly compare configurations | E1/E2: compatible runtime if available, Q8/Q4/2-bit gate; Mobile TinyMMLU/IFEval + Edge CNN/DM/BFCL | Quality/performance table, unsupported matrix |
| **Week 3** | Context/decoding/energy | E3 context; E4 n-gram if supported; E5 10-minute stability; optional rocprofv3 explanation | Context curves, energy/thermal scope, diagnostic trace |
| **Week 4** | Reproducible result and recommendation | Pareto archive, TTFT-target selection, independent confirmation runs; report | Trade-off table, latency-target recommendation JSON, figures, documented CLI |

## Experiment priority and stopping rules

1. **Must finish:** One tested runtime, two quantizations, MLPerf Mobile input integration, repeatable timing, task quality, persisted trial metadata, deterministic recommendation.
2. **Strong additions:** Edge summarization and BFCL adapter, another runtime, 2-bit, low-rate energy/thermal collection.
3. **Stretch:** rocprofv3 deep trace, advisor-guided search improvement vs fixed search, Intel/Mac, phone deployment.
4. **Out of scope:** Kernel modifications, RSI, source patch generation, multi-agent, full MAP-Elites.

**Stop adding modules** once a fresh machine with required dependencies can run the baseline, produce a trade-off table, and recommend a measured configuration by latency target. The course task still requests a phone-runnable script; laptop-only evaluation must be explicitly flagged as incomplete for that particular deliverable unless course staff approve the platform change.

## Practical input setup

- **Mobile**: clone the [mobile_app_open](https://github.com/mlcommons/mobile_app_open) and [mobile_open](https://github.com/mlcommons/mobile_open) repositories at pinned release/tag, then locate their TinyMMLU/IFEval input manifests, validator format and performance mode. Avoid editing the upstream data.
- **Edge**: use the [MLPerf Llama3.1-8B reference instructions](https://github.com/mlcommons/inference/blob/master/language/llama3.1-8b/README.md) for CNN/DailyMail; use the [Edge Agentic reference](https://github.com/mlcommons/inference/blob/master/language/edge-agentic/README.md) for BFCL v4 access/validation. Handle their separate dataset licenses and authorization requirements.
- For **Qwen3.5-2B**, generated outputs are *non-official MLPerf-derived comparisons*. For a more faithful Mobile reference control, optionally run the official Llama 3.2 3B model and format on the same task set.
- MLPerf Mobile's full protocol uses many more samples than the project 50-task subset. Persist `source_mode: mlperf_derived_subset`, not `official_mlperf`.

## First executable CLI contract (to implement)

```bash
bench probe --device amd
bench datasets verify configs/experiments/mvp_2x2.yaml
bench plan configs/experiments/mvp_2x2.yaml
bench run configs/experiments/mvp_2x2.yaml
bench compare results/amd_qwen35_2x2_v3
bench recommend results/amd_qwen35_2x2_v3 --ttft-ms 500 --min-quality 0.75
```

The 500 ms and 0.75 settings are **example constraints**, not prevalidated feasible requirements. Recommendation must report `NO_FEASIBLE_MEASURED_CANDIDATE` rather than invent a winner.
