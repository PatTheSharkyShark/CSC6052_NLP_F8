# Validation receipts

Commands run from the NLP root unless noted. The reproducible root entry point is `bash reports/plan12_overnight_20261207/reproduce.sh`. It runs tests and read-only replay by default. Hardware runs require `--smoke FRESH_ID`.

| Check | Outcome | Reproduction or record |
|---|---|---|
| NLP contract baseline | Exit 0, 26 passed | `.venv/bin/python -m pytest -q tests/contracts` before edits · [log](baseline-tests.log) |
| Donor GPU and process observer contracts | Initial exit 2, two collection errors for missing import root. Retry exit 0, 10 passed | `D=$(realpath ../../prefetch/PPrefecth); PYTHONPATH="$D" PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q -p no:cacheprovider "$D/experiment_harness/tests/test_gpu_analyzers.py" "$D/experiment_harness/tests/test_process_observer.py"` · [initial](donor-tests.log) · [retry](donor-tests-retry.log) |
| Unrestricted pytest | Exit 2, eight vendored llama.cpp collection errors. No dependency installation was attempted. | `.venv/bin/python -m pytest -q` · [log](final-tests.log) |
| NLP contracts and integration | Exit 0, 42 passed | `.venv/bin/python -m pytest -q tests` · [reproduction log](reproduce.log) |
| Bounded hardware | Exit 0, eight completed runs, two legal configurations | `PATH=/opt/venvs/rocm10-venv/bin:$PATH timeout --signal=INT --kill-after=30s 25m .venv/bin/python reports/plan12_overnight_20261207/smoke.py amd_plan12_smoke_20261207 --execute`. Original ID is already used. Replay existing data or provide a fresh ID. [Plan](smoke-plan.json) · [timing and exit](smoke-receipt.txt) · [stdout](hardware-smoke.log) · [GPU before](smoke-gpu-before.json) |
| Formal replay and raw reconciliation | Exit 0. Six LLM rounds, eight Basic rounds, 90 baseline copies checked per arm, 9 profiler captures reconciled, 287 verified pairs | `.venv/bin/python reports/plan12_overnight_20261207/check_evidence.py` after exporting both dashboards · [initial gate typo](evidence-check-initial.log) used the receipt rather than projected field name · [corrected check](evidence-check.log) |
| Firefox headless offline | Exit 0 at 1440×900 and 1920×1080 | `/snap/bin/geckodriver --port 45263` and `.venv/bin/python reports/plan12_overnight_20261207/browser_check.py` · [log](browser-check.log) |
| Static | Exit 0 | `node --check src/edgellm/dashboard/templates/dashboard.js` and `git diff --check` |

## Bounded hardware results

Device AMD Strix Halo PCI `0000:c5:00.0`, ROCm0 gfx1151, kernel `7.3.0-11-generic`, ROCprofiler 1.3.5. The pinned replay-fixed llama-server build identifies server SHA `6722d50580344d923e0590a38127c27958c893d89ed073a3a46d08bd7558c38e` and HIP library SHA `34671ba8785b129261ee88283a17140ff0777c3e4e318f0bbbeaa2199f4f017a`. Qwen3.5-2B Q4_K_M revision `f6d5376be1edb4d416d56da11e5397a961aca8ae`, standard decoding, 8 threads, batch 512, ubatch 128, f16 KV, Flash Attention on. Both speed runs used 512 input and 256 actual output tokens. Four eligible development QA items were scored separately. No Advisor was launched.

| Requested / actual GPU placement | Dev pass | Clean TPS | Clean TPOT ms/token | Independent energy J/100 output tokens | GPU diagnostic |
|---|---:|---:|---:|---:|---|
| all / 25 of 25 | 2/4 | 115.570 | 8.653 | 56.584 | 176,563 dispatches; 1,982.157 ms summed, 1,979.898 ms union |
| 12 / 12 of 25 | 2/4 | 65.168 | 15.345 | 112.329 | 84,874 dispatches; 1,284.717 ms summed, 1,284.073 ms union |

- Manifest links for full offload [clean](../../results/amd_plan12_smoke_20261207/runs/r-81be797e6c3d4824a8cc14128491081f/manifest.json), [quality](../../results/amd_plan12_smoke_20261207/runs/r-e4ae963cdd2f4c0fa49af28cc7659fa1/manifest.json), [diagnostic](../../results/amd_plan12_smoke_20261207/runs/r-778f1425daee400a91e34951803acddb/manifest.json), [energy](../../results/amd_plan12_smoke_20261207/runs/r-c51f3bd08daa4c25b02d682cb07965e1/manifest.json).
- Manifest links for partial offload [clean](../../results/amd_plan12_smoke_20261207/runs/r-3b98e066aeb44e3496692ccf2b6adf63/manifest.json), [quality](../../results/amd_plan12_smoke_20261207/runs/r-595af0485ea24401bb7962b994792fc1/manifest.json), [diagnostic](../../results/amd_plan12_smoke_20261207/runs/r-5046fbe2d6354e5cb240376b38ab1f38/manifest.json), [energy](../../results/amd_plan12_smoke_20261207/runs/r-9b6277284e19436ba26352d1c30a1b17/manifest.json).
- Partial placement perf attached to server PID 40249. Cycles, task clock, aggregate faults and context switches all reported 100% running. Both collectors exited via the recorded SIGINT after the request. RSS/PSS/HWM were separate post-request process readings. [Perf receipt](../../results/amd_plan12_smoke_20261207/runs/r-5046fbe2d6354e5cb240376b38ab1f38/traces/native/cpu_trace/collector.json) · [Raw counters](../../results/amd_plan12_smoke_20261207/runs/r-5046fbe2d6354e5cb240376b38ab1f38/traces/native/cpu_trace/perf_stat.csv)
- Full and partial package-power windows were bracketed. Largest respective in-window sampling gaps were 52.5 ms and 61.1 ms, below the existing 200 ms limit. Power was independently integrated to 144.853809 J and 287.562746 J. The existing peak is the peak of the clipped integral's sampled and interpolated boundary values. [Evidence check](evidence-check.log) · [Linux APU SoC sensor definition](https://docs.kernel.org/gpu/amdgpu/thermal.html#hwmon-interfaces)
