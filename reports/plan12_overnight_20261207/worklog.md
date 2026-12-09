# Plan 12 work log

| Local time (+08) | Work | Result | Evidence |
|---|---|---|---|
| 21:21 | 12A read all four instructions and both repositories | PASS | Baseline 26 contracts, formal archive baseline export and donor source inventory |
| 21:21 | 12A host preflight | PASS | Idle AMD SMI, rocprofv3 1.3.5, perf 7.3.1, fixed PPT sensor in [preflight.log](preflight.log) |
| 21:22–21:24 | 12B–12E read-only dispatch analysis and Resources, scoped process snapshots and package-energy replay | PASS | Changes under `src/edgellm/`; statistics and F0 provenance verified separately below |
| 21:24 | 12F start two-candidate smoke | RUNNING at launch | [Execution receipt](smoke-receipt.txt), [plan](smoke-plan.json), [log](hardware-smoke.log). 25 min timeout; SIGINT then 30 s grace |
| 21:24 | Donor tests | FAIL then PASS | Initial import path missing [log](donor-tests.log). Read-only retry using donor PYTHONPATH, 10 passed [log](donor-tests-retry.log) |

| 21:29 | 12G regression and review | START | Smoke complete; no further hardware runs. |
| 21:32 | 12F smoke and 12G review | PASS | Eight completed runs, 75.22 s. 42 NLP tests passed, nine raw traces reconciled, archived trajectories and F0 matched. Firefox passed both sizes. |
| 21:32 | 12G compatibility and handoff | PASS | Live 1,728 legal pool hash and pinned runtime build match historical records. Kernel differs. Review pack links verified and source patch checked. |
