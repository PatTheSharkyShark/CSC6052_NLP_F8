# Source changes

Base `592bbabd23f5ce45d81be6b8136200d0acb89423`. Changes are in the working tree. [Reproducible source patch](implementation.patch)

| File | Change |
|---|---|
| `src/edgellm/analysis/dispatch.py` | Reuse one CSV reader from the existing timeline and summarize family duration distributions at capture scope. Request-local normalization requires verified bounds and actual tokens. |
| `src/edgellm/analysis/resources.py` | Report raw per-process perf and memory evidence with explicit scope. Reuse existing independent package-energy normalization. |
| `src/edgellm/collectors/perf.py` | Confirm effective offload/PID before attach, retain perf process exit codes, and support opt-in process RSS/PSS/HWM snapshots after the measured request. |
| `src/edgellm/dashboard/timeline.py` | Project full-capture summary, CPU, memory and independent energy into existing run windows. Bounded smoke export includes each of the two candidate run types. |
| `src/edgellm/dashboard/templates/dashboard.js` | Show measured run scope, kernel family, CPU/memory and energy on Resources. |
| `tests/contracts/test_plan12_evidence.py` | Exercise overlap/clip, fused/unknown, zero token guard, perf validity, memory domain isolation and energy integration. |

No change to kernel code, runtime adapter, search, ranker, F0, formal configs or persisted input archives. The per-process memory read is opt-in and takes place after a diagnostic request. Future diagnostic evidence should keep its tool/clock and effective-placement receipts. The old archive's F0 retains its historical attribution fields. Plan 12 does not promote those legacy intersections into new request attribution.
