# Archive job submission

The unit `nlp-f8-plan13a-archive.service` was verified running after submission, invocation `155aabee19da41aa8dbf1472e96954b7`, initial PID `228686`. Its worker waits for `nlp-f8-formal-freeze.service` to exit and takes the hardware lock before beginning compressed archive I/O. The formal unit was in the formal comparison stage at submission.

```bash
systemd-run --user --unit=nlp-f8-plan13a-archive --property=WorkingDirectory="$PWD" --property=StandardOutput=append:"$PWD/reports/plan13a/run.log" --property=StandardError=inherit /bin/bash "$PWD/reports/plan13a/run.sh"
```

Read `stage`, `exit-code`, `pilot.json` and `verified-summary.json` for final status and measurements. The worker does not delete originals.
