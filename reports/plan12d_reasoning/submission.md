# 12d-B submission

The bounded job runs in user systemd unit `nlp-12d-b-reasoning.service`, invocation `8e9974c155db42c2a72533cf8eda1d95`. Submission verification found it running with PID 208239.

The job uses `reports/plan12d_reasoning/run.sh` and logs to `run.log`. It first runs three exact frozen F0 inputs through the pinned Qwen4 server with 65,536 context, 8,192 generated tokens and a 2,048-token reasoning budget. The server extracts reasoning separately and the existing V2 parser still requires a complete final response. Native completion token details are recorded when provided. Separately tokenized reasoning and final text counts are estimates and need not sum to native usage. `replay.json` holds raw final responses, validations and memory observations.

Only a successful replay with reasoning on all three cases and at least one valid new proposal permits the bounded smoke to start. The existing comparator writes both arms under `results/amd_feedback_12d_qwen4_thinking_smoke_v1`. The worker writes its terminal status to `exit-code`. The formal configuration preflight uses Qwen3 provisionally and enables the existing impact report. No formal experiment is submitted. Advisor selection and semantic comparison await the resulting evidence.
