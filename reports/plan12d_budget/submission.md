# 12d-C qualification submission

The systemd user unit `nlp-12d-c-budget.service` was verified active and running after submission. Invocation ID `3e803d5b75414d908bdd49734e624c90`. Main PID at verification `222026`.

From the repository root, the submission command was

```bash
systemd-run --user --unit=nlp-12d-c-budget --property=WorkingDirectory="$PWD" --property=StandardOutput=append:"$PWD/reports/plan12d_budget/run.log" --property=StandardError=inherit flock -n "$PWD/results/.scheduler.lock" /bin/bash "$PWD/reports/plan12d_budget/run.sh"
```

The script runs Extended-2X and then Extended-3X. Each profile runs the frozen replay before its separate long-input probe. The baseline receipt is in `reports/plan12d_reasoning/replay.json`. Outputs go to `extended-2x/`, `extended-3x/`, `qualification.md`, and `exit-code` under this directory. The exit-code file records overall script completion.

Semantic review, deployment selection and the bounded live integration test depend on the qualification results.
