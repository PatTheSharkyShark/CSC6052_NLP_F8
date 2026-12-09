# Local Advisor response audit

## Source of the 160-character cutoff

- **Prompt and generation.** The Plan 12b prompt explicitly requested at most 160 characters. The server received a constrained JSON response format and separately had a 512-token maximum for the entire response.
- **Schema and grammar.** `ParameterChange.rationale` emitted `maxLength: 160`. llama.cpp's `common/json-schema.cpp` reads that bound and `common/json-schema-to-grammar.cpp` turns it into bounded character repetition. The archived chopped sentences reached 159–160 characters, including text ending mid-word. The grammar can close the JSON string at the bound, so the outer JSON can remain valid even when the sentence ends mid-thought.
- **Parser and archive.** Pydantic validated the length and did not slice the string. The archive saved already-bounded proposal text and discarded the raw generation and its termination metadata.
- **Dashboard.** The decision inspector rendered archived rationale text directly. It had no second 160-character limit.

## Revised path

The schema allows 2,048 characters per rationale and requires separate observations, hypotheses, conclusions, uncertainties, and per-proposal expected impact and validation focus. The Advisor reserves 4,096 tokens and one safety token before constructing F0, including room for one retry instruction. Each generation records response content, server usage, finish reason, and the validated response. A non-stop finish, empty content, or schema error triggers one retry. An invalid generation cannot produce candidates.

The pinned Qwen3-30B-A3B GGUF reports a native training context of 32,768. The verified Advisor configuration enables YaRN with a factor of 2 using the pinned server. Its launch reported a 65,536-token context, 49/49 layers offloaded, and a 6,144 MiB ROCm KV buffer. Benchmark settings remain 32K and 256 output tokens. [Qwen model documentation](https://huggingface.co/Qwen/Qwen3-30B-A3B#processing-long-texts)

## Exact Round 1 F0 replay

The replay checks the hash of the original prompt, then sends the same serialized F0 with only the instructions revised. In the initial 32K control, the server returned `stop` with 13,076 prompt tokens and 498 completion tokens. Both proposals ended with complete rationales of 253 and 267 characters. Both ground their hypothesis in parent-1's measured 85% peak GPU activity and 176,563 kernel dispatches. The analysis additionally cites TPOT of about 8.35 ms and package energy of about 66.22 J/100 tokens. The actual effect of reducing GPU layers or disabling Flash Attention remains a hypothesis.

- [32K control receipt](round1-replay.json)
- [64K replay receipt](65536/round1-replay.json)
- [Pinned model launch and generation details](round1-server.log)
- [Regression log](regression.log)

```bash
export PATH=/opt/venvs/rocm10-venv/bin:$PATH
.venv/bin/python reports/advisor_analysis/replay_round1.py reports/advisor_analysis/replay-new
.venv/bin/python -m pytest -q tests
.venv/bin/bench compare-feedback configs/experiments/feedback_advisor_analysis.yaml
```

## Live verification

The 32K comparison was interrupted during baseline collection after confirming the model’s supported 64K YaRN route. Its partial archive remains separate. The 64K comparison uses `amd_feedback_advisor_analysis_v2`.

The first live LLM round accepted two anchors and measured both, then did the same in Round 2. Round 2 submitted 36,664 and 38,821 prompt tokens in actual Advisor requests, exceeding the old context. The archived response content revalidates against the parsed records, and accepted anchor IDs link to completed non-simulated benchmark manifests. [Live verifier](verified-live.log)

Firefox checked the exact text of every visible Round 1 rationale, including rationales over 160 characters. It also checked each analysis section and the collapsed raw completion metadata. [Browser evidence](browser.log)

## Final replay and comparison

The final 64K replay returned `stop` with 13,164 prompt tokens and 560 completion tokens. It produced complete rationales of 417 and 422 characters. The first cites parent-1's recorded `gpu_activity_peak_pct` of 85.0 for testing partial offload. The second cites parent-1's recorded `explicit_memory_copy_bytes` of 1,569,708,032 for testing q8_0 KV. Both values match the archived F0 diagnostics. Those measurements motivate tests. They do not establish that partial offload or q8_0 will improve the outcome. The final replay used refined instructions to check that the cited values and parameter transitions belong to the selected parent. The live comparison used the preceding wording under the same response contract and context configuration.

- [Final replay receipt with exact F0 hash and full response](final-replay/round1-replay.json)
- [Completed live comparison](comparison.md)
- [Live Feedback Inspector](dashboard/dashboard.html)
