# Final Advisor Freeze

The primary Advisor is pinned Qwen4-35B-A3B Q4_K_M with Thinking enabled and a 131,072-token slot. The runtime receives a 32,768-token reasoning budget and a shared 57,344-token completion cap, leaving a nominal 24,576 tokens after full reasoning use. F0 can use up to 73,727 tokens including the template and retry prefix. The Advisor timeout is 5,400 seconds per request.

The effective formal configuration matches the preceding formal benchmark configuration after excluding only experiment identity, Advisor settings and enabling the existing impact report. Twelve targeted contract tests passed. Shell syntax and Git whitespace checks passed.

## Submission

The systemd user unit `nlp-f8-formal-freeze.service` was verified running with invocation `8e4d9adbc3a0474586febe11c68cc53c` and initial PID `225061`.

```bash
systemd-run --user --unit=nlp-f8-formal-freeze --property=WorkingDirectory="$PWD" --property=StandardOutput=append:"$PWD/reports/formal_freeze/run.log" --property=StandardError=inherit /bin/bash "$PWD/reports/formal_freeze/run.sh"
```

The worker takes the hardware lock for one Advisor connectivity and budget check. On success it releases the lock and invokes `./boot.sh --formal`, which runs the environment probe and paired comparator with its own hardware lock. The comparator generates the comparison and existing configuration impact report in `results/amd_feedback_12d_final_formal_v2/`. The worker records stage and final exit code alongside this file.

Historical dump review has produced an inventory of direct dependencies. Historical data remains retained pending verification of indirect dependencies. Read the formal archive before completing remaining F8 experiments, repository consolidation, regression testing, and the final publication package.
