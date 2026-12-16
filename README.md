# On-Device LLM Benchmark & Optimization Framework

A modular framework for comparing local llama.cpp inference configurations, collecting profiler evidence, and recommending verified configurations through a feedback loop.

## Select a backend and run an experiment

Choose a configuration with a fixed benchmark backend for feedback runs. CPU,
ROCm and Vulkan share the same llama.cpp adapter. CUDA requires a compatible
pinned build and visible NVIDIA GPU. Capability detection checks the device
reported by the selected binary, and startup verifies effective GPU layer
placement. Configure the device, model hashes and backend environment in YAML.

```bash
python -m pip install -e '.[test]'
bench plan configs/experiments/backend_cpu_basic.yaml
bench probe --config configs/experiments/backend_cpu_basic.yaml
bench run configs/experiments/backend_cpu_basic.yaml
bench compare-feedback configs/experiments/backend_vulkan_smoke.yaml
python -m pytest -q tests
python reports/plan14/build-observatory.py
```

The Basic CPU and Vulkan profiles work without an LLM Advisor. The paired
smokes use the separately configured frozen Qwen4 ROCm Advisor after each
benchmark phase. Use the CUDA sample to configure a CUDA build and its
physical NVIDIA SMI device. CPU perf and NVIDIA SMI evidence depend on host
permissions and tool availability. Vulkan never schedules HIP profiling in
the portable profiles. GPU-only power, package power and process memory have
separate measurement domains.

| Experiment class | Configuration files under `configs/experiments/` |
|---|---|
| Frozen feedback | `feedback_12d_final_formal.yaml`, `feedback_12d_final_formal_5seeds.yaml` |
| Frozen F8 measurements | `f8_backend.yaml`, `f8_context.yaml` |
| Portable feedback smoke | `backend_cpu_feedback_smoke.yaml`, `backend_vulkan_smoke.yaml`, `backend_cuda_smoke.yaml` |
| Basic-only portability | `backend_cpu_basic.yaml`, `backend_vulkan_basic.yaml` |
| Historical qualification and replay | `feedback_09a*`, `feedback_10*`, `feedback_12b*`, `feedback_12c*` and `feedback_12d_qwen4*` |

Open `reports/plan14/observatory/dashboard.html` for the offline comparison
suite. It also links to original evidence and the historical cold-trace
restoration manifest. See the [Plan 14 operational record](reports/plan14/baseline.md)
for local qualification details.

## Run the 2×2 baseline

Install the CLI from the repository root. The simulated experiment exercises the full pipeline and writes separately marked results.

```bash
python -m pip install -e '.[test]'
bench run configs/experiments/mock_2x2.yaml
python -m pytest -q tests
```

For real runs, build HIP-enabled `llama-server` from the pinned upstream checkout under `third_party/llama.cpp`. The [experiment](configs/experiments/mvp_2x2.yaml) includes the [AMD device settings](configs/devices/amd395.yaml) and the [Q4/Q8 model paths and hashes](configs/models/qwen35_2b.yaml). The paths resolve relative to the experiment YAML directory. Keep both dataset snapshots under `data/benchmarks/` as configured.

```bash
bash scripts/build_llamacpp.sh
bench datasets verify configs/experiments/mvp_2x2.yaml
bench probe --device amd
bench plan configs/experiments/mvp_2x2.yaml
bench run configs/experiments/mvp_2x2.yaml
bench compare results/amd_qwen35_2x2_v3
bench recommend results/amd_qwen35_2x2_v3 --ttft-ms 500 --min-quality 0.5
python scripts/verify_rocm.py results/amd_qwen35_2x2_v3
```

The build script writes to `third_party/llama.cpp/build-release` and explicitly sets the HIP Release flags to `-O3 -DNDEBUG`. It accepts `F8_HIP_COMPILER`, `F8_ROCM_PATH`, and `F8_HIP_DEVICE_LIBS` for split ROCm installations. This host used the ROCm SDK's `lib/llvm/bin/clang++` and `lib/llvm/amdgcn/bitcode`, with `/usr` as the ROCm library root.

The current baseline is `amd_qwen35_2x2_v3`. The earlier `v2` run used a build whose HIP compile commands lacked optimization flags. Run manifests now record the server and HIP library hashes plus the available CMake build settings.

The baseline runs five repetitions for each CPU/ROCm and Q4/Q8 combination. It uses two pinned TinyMMLU questions with a zero-shot letter prompt and two pinned IFEval instructions scored with their strict rules. This small, [MLPerf-derived](https://mlcommons.org/2026/06/mlperf-mobile-v6/) integration workload gives a coarse quality check. TTFT means time to the first visible streaming chunk.

ROCm startup requires the expected device and full model-layer offload. The separate AMD SMI profile records engine activity and attributes compute to the llama-server PID during request windows. The verifier also checks the layer-offload logs for the benchmark repetitions and CPU controls.

Re-running the command resumes missing slots and reuses validated evidence. Add `--retry-failed` to retry failed slots. The experiment keeps original attempts, indexed by candidate, profile, and repetition, and rebuilds the comparison, Pareto frontier, and recommendations under `analysis/`.

Each `bench run` writes `run.log.md` in the experiment results directory.
Each round's table lists tested modes as columns and configuration fields and
metrics as rows. Follow-up tables keep the earlier results with their original
measurement rounds and add a column for each newly tested configuration.
The complete evidence is available in `runs/` and `advisor_rounds/`.

## Run the 3×3 feedback experiment

Use the pinned CPU, ROCm and Vulkan build and the local Advisor described in
the [feedback integration guide](docs/07_feedback_3x3_integration.md).

```bash
bench datasets verify configs/experiments/feedback_3x3.yaml
bench probe --device amd --config configs/experiments/feedback_3x3.yaml
bench plan configs/experiments/feedback_3x3.yaml
bench run configs/experiments/feedback_3x3.yaml
bench compare results/amd_feedback_3x3_v4
```

The experiment records five untraced speed runs and a separate development
quality pass per candidate. It profiles selected baseline configurations,
then profiles each successfully measured follow-up separately and sends
its diagnostic summary and cumulative test history to the next Advisor round.
Search stops when the same feasible
configuration wins `search.settings.stable_winner_rounds` consecutive feedback
rounds (default 3) or when no legal new candidates remain. Open
`analysis/feedback_stop.json` for the exit reason, `analysis/configuration_map.md`
for the nine cells, and `analysis/recommendations.json` for the held-out check.

## Run the fixed-ROCm M×N search

The [108×27 plan](docs/09_map_elites_matrix.md) describes the matrix and the
MAP-Elites feedback loop. The configuration uses the existing pinned llama.cpp
build and a separately verified Qwen3.5-0.8B Q4_K_M draft artifact.

```bash
.venv/bin/bench plan configs/experiments/feedback_m108_n27.yaml
.venv/bin/bench run configs/experiments/feedback_m108_n27.yaml
```

`plan` prints the legal pool size and the nine reproducible Round 0 candidates.
Results are stored under `results/amd_feedback_m108_n27_v1/`.

## Run the feedback comparison

The [stage 10 plan](docs/10_next_search_development_plan.md) defines a shared
nine-candidate Round 0, separate histories, and quality-first ranking. Build the replay-fixed server alongside
the pinned `build-feedback` Ninja build before running the regression or formal
comparison.

```bash
.venv/bin/python scripts/build_llama_replay_fix.py
.venv/bin/python scripts/verify_llama_replay_fix.py
./boot.sh --test
./boot.sh --formal
./boot.sh --formal-default-dataset
```

`./boot.sh` defaults to hardware regression. `--formal` uses 105 pinned
development cases and a separate 100-case confirmation workload.
It stops after three consecutive follow-up rounds with the same winner, or
after ten follow-up rounds at most. Use `--formal-105-two-rounds` to select
the archived fixed-budget protocol.
`--formal-default-dataset` uses the original development split with the same
confirmation workload and a different experiment ID. Formal runs perform five
untraced speed measurements, three separate package energy runs and three
repetitions per diagnostic selection. The package power
source is the configured APU's amdgpu hwmon PPT sensor. [Linux amdgpu power sensors](https://docs.kernel.org/gpu/amdgpu/thermal.html)

`dump.full_ratio` sets the global fraction of quality answers retained in full.
`dump.full_ratio_by_task` overrides that fraction by task in the expanded
configuration. The deterministic selection is shared across candidates and
policies. All cases are scored, and compact cases retain their score records.
With `dump.rocprof_last_only`, all diagnostic repeats contribute to feedback,
and only the last repeat retains the native ROCprof capture files.

Both formal policies run to their configured automatic stopping conditions.
The paired run writes `comparison.md` and `comparison.json` under `results/`.
New runs select the highest weighted score among candidates that meet the
quality and TTFT constraints. The defaults give 70% to development pass rate,
15% to TPOT, 5% to TTFT and 10% to package energy. Pass rate is already a
fraction. TPOT, TTFT and energy use `clamp(1 - value / scale, 0, 1)`, with
scales of 40 ms/token, 500 ms and 300 J/100 tokens. If energy is unavailable or incomparable across eligible
candidates, the remaining weights are rescaled for the whole comparison.
After both branches finish independent confirmation, the local Advisor writes
`configuration_impact_report.md` with links to the measured single-axis pairs.
The report evidence and Advisor requests and replies are kept in the same
experiment directory.

To measure a fresh regression, set a new `experiment_id` in
`configs/experiments/feedback_10_weighted_regression.yaml`. The same ID resumes or
replays the existing archive.

Append `--probe-only` to check readiness, `--retry-failed` to retry failed run
slots, or `--report-only` to regenerate the report from a completed archive.
Use `--formal-stage10 --report-only` to replay the previous Stage 10 run.
`--formal-09a`, `--test-09a` and `--phase1` select earlier protocols. Set
`F8_ROCM_VENV` if your ROCm tools use a different virtual environment.
For a single branch, set `search.name` to `llm_guided_search` or
`heuristic_local_search` in the selected YAML and run `.venv/bin/bench run`
with that file.

## Browse saved experiments offline

Export a saved comparison and open its dashboard in a browser.

```bash
.venv/bin/bench observatory results/amd_feedback_10_weighted_v1
xdg-open results/amd_feedback_10_weighted_v1/observatory/dashboard.html
```

The dashboard shows the configuration map, both feedback trajectories, raw
proposal attempts, request traces, and paired configuration evidence. It reads
the existing archive without launching benchmarks, profilers, or an advisor.
Keep the export with its archive to use links to original artifacts. Use
`bench observatory --help` to export a specific run or time window.
See [the observatory plan](docs/11_observatory_plan.md) for evidence scope.

Prepare the independent 10-minute stability assessment from a validated
winner with `bench sustained ARCHIVE --branch llm_guided_search`. The
default invocation prints the pinned workload, candidate, and output path.
The assessment is executed only with `--execute`. Completed reports are read
by the observatory and excluded from search ranking.

## Architecture schematic

![End-to-end framework architecture](docs/architecture.svg)

**Original project contract:** **Compare** runtimes, quantizations, context sizes and decoding approaches → **Measure** latency, speed, memory, energy, quality and 10-minute stability → **Deliver** a reproducible measurement script, trade-off table and recommended configurations for latency targets.

### How the feedback loop works

1. **Explore:** capability checks + local LLM guidance + optional [Optuna](https://github.com/optuna/optuna) generate valid candidate configurations.
2. **Benchmark & profile:** run identical model/task inputs; use runtime-native statistics and existing external profilers. Store both results and original traces.
3. **Analyze & archive:** score NLP outputs, compute performance metrics, retain Pareto/non-dominated and per-target best candidates.
4. **Refine:** feed measured evidence back to the local LLM/searcher to select the next trials. Final recommendations use **measured constraints**, not model guesses.

**Optional human-in-the-loop path:** an LLM suggests an implementation improvement → a developer manually patches the runtime/kernel → register a new source variant → re-run the *same* benchmark and correctness checks. No automatic code editing or new kernel generator is required.

## Scope: Compare → Measure → Deliver

| Compare | Measure | Deliver |
|---|---|---|
| llama.cpp / MLC-LLM / ExecuTorch / MNN / MLX / Android AICore (as supported) | TTFT and decode tokens/s | Reproducible measurement script (**phone support is a project target**) |
| Q8 / Q4 / 2-bit; standard / speculative / n-gram decoding | Peak memory; energy per 100 tokens | Configuration trade-off table |
| Context lengths, same model and prompt set | Task accuracy; 10-minute thermal stability | Recommended configuration per latency target |

The fixed task suite includes QA, summarization, tool calling, long-context tasks, and one image input where a vision-capable model/runtime is available. Development can start on AMD AI Max+ 395, Intel Lunar Lake 258V and Apple M4 laptops; **phone compatibility must be validated separately** to satisfy the original deliverable.

## External integrations (we reuse these tools)

| Interface | Tools / documentation |
|---|---|
| **Inference runtimes** | [llama.cpp](https://github.com/ggml-org/llama.cpp), [MLC-LLM](https://github.com/mlc-ai/mlc-llm), [ExecuTorch](https://github.com/pytorch/executorch), [MNN](https://github.com/alibaba/MNN), [MLX](https://github.com/ml-explore/mlx), [Android AICore](https://developer.android.com/ai/aicore) |
| **Native benchmarks** | [llama-bench](https://github.com/ggml-org/llama.cpp/tree/master/tools/llama-bench), [llama-server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server) |
| **AMD tracing** | [rocprofv3 / ROCprofiler-SDK](https://rocm.docs.amd.com/projects/rocprofiler-sdk/en/latest/), [ROCm Systems Profiler](https://rocm.docs.amd.com/projects/rocprofiler-systems/en/latest/), [ROCm Compute Profiler](https://rocm.docs.amd.com/projects/rocprofiler-compute/en/latest/), [AMD SMI](https://rocm.docs.amd.com/projects/amdsmi/en/latest/) |
| **OS / I/O tracing** | [Linux perf](https://perf.wiki.kernel.org/index.php/Main_Page), [BCC / eBPF](https://github.com/iovisor/bcc) |
| **Other devices** | [Intel VTune](https://www.intel.com/content/www/us/en/developer/tools/oneapi/vtune-profiler.html), [Apple Instruments / Metal tools](https://developer.apple.com/metal/tools/) |
| **Trace exploration / search** | [Perfetto](https://ui.perfetto.dev/), [Optuna](https://github.com/optuna/optuna) |

Deep profiling runs are distinct from timing benchmark runs because instrumentation can perturb throughput. Hardware-specific counters and energy domains are recorded, not silently treated as equivalent.

## Proposed inputs and outputs

```text
INPUTS                                      OUTPUTS
experiment.yaml (comparison matrix)  -->    manifest.json (provenance)
model + fixed NLP-50 dataset          -->    runs.jsonl (outputs + native timings)
latency / accuracy / energy targets   -->    traces/ (raw external-tool artifacts)
                                           tradeoffs.csv / figures/
                                           recommendations.json + optimization_guide.md
```

**Planned module interfaces:** `ConfigurationExplorer` · `DatasetProvider` · `RuntimeAdapter` · `ProfilerAdapter` · `Analyzer` · `LocalLLMAdvisor`.

Rebuild the schematic with `python docs/render_schematic.py`. The editable data-flow diagram and contracts are in [the data-flow design](docs/06_dataflow.md).

**Guiding principle:** existing engines execute inference, existing profilers capture evidence, and *our framework* owns the experiment protocol, data normalization, comparison, feedback and recommendation.

### Optional Qwen3.5-2B text runtime smoke tests

Use separate Python environments for MNN 3.6.2 on CPU and Transformers
5.17.0 with PyTorch 2.13 ROCm on GPU. Each interpreter needs the framework
and its dataset dependencies. Stage the named snapshots from HF Mirror at
the directories in the two runtime YAML files. Preflight checks Git blob IDs
for regular files and SHA-256 for LFS weights.

```sh
.venv-mnn/bin/python -IB -m edgellm.cli run configs/experiments/runtime_mnn_smoke.yaml
.venv-hf/bin/python -IB -m edgellm.cli run configs/experiments/runtime_transformers_smoke.yaml
```

Both profiles use two TinyMMLU and two IFEval prompts with greedy decoding
and a 256-token limit. Transformers repeats the workload separately for AMD
SMI verification. MNN's blocking API leaves TTFT unavailable. These single
passes with different precisions and timing sources are integration checks
and cannot establish a runtime speed ranking.

### Unified runtime feedback search

`configs/experiments/feedback_runtime12.yaml` adds 16 explicit CPU configurations
to the 1,728 legal ROCm configurations. The planner unions complete rows with
the original matrix. The sampler groups native formats by nominal bit width,
while measurements and duplicate checks retain each exact configuration.
Nine seeds cover at least four runtimes before feedback starts. Qwen4 directly proposes up to nine unseen
configurations per follow-up. The framework validates each proposal and leaves
unused slots empty. Basic Feedback retains its existing expansion policy.

Run with the project HF interpreter, with HQQ 0.2.8.post2, MLX and MLX CPU
0.32.5, MLX-LM 0.32.2 and mistralrs 0.9.5 available on its import path.

```sh
export RAYON_NUM_THREADS=8 OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8 HF_HUB_OFFLINE=1
.venv-hf/bin/python -IB -m edgellm.cli run configs/experiments/feedback_runtime12.yaml
```

The development and confirmation sets each contain three prompts per text task.
Speed uses the original controlled prompt. Client TTFT measures request start
to first content. Client TPOT divides the remaining delivery time by reported
completion tokens minus one. Compare within this protocol only. The archived
runtime payload retains native timings and model provenance. A configuration
passing static checks still needs successful hardware measurement.
