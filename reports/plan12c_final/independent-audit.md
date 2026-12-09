# 12c-Final independent audit

Reviewed the [work guide](../../12c_final_work_guide.md), current evidence resolver and Advisor path, prompt fitting, Analyzer scoring, historical fixtures and generated impact rows. No source files were modified and no hardware jobs were launched for this audit.

| Gate | Interim result | Independent finding |
|---|---|---|
| A1 | PARTIAL | The new schema validates evidence IDs without round-tripping model-provided numbers. The guided path resolves refs against each fitted request’s hash and scope, checks parent ownership and availability, and preserves the v1 parser. Existing contract tests exercise trimmed, stale, wrong-parent and wrong-scope cases. At inspection, the clean-profile ref record named the candidate without carrying the benchmark/quality/energy run appropriate to that metric. New live receipts were pending. |
| A2 | PARTIAL | The ranking calls the existing feasible-rank and weighted-score code and partitions individual-metric leaders by comparable signatures. The fitter strips absent aliases/refs and pairs, preserves the objective leader when possible and checks actual tokens. The submitted pair rows report values and deltas but the initial implementation did not expose per-metric signature/sample count in those rows. A large fixed retry section can still cause a bounded fit failure. The new live request was pending. |
| A4 | VERIFIED for effect-size artifacts | Independently checked all 370 pair rows and 168 grouped aggregate rows. The inputs reconcile to 287 historical plus 40 LLM and 43 Basic smoke pairs, with 370 distinct run-qualified keys after deduplication. Each metric delta matches canonical target minus baseline, passing-rate values are converted to percentage points, and the aggregate counts, medians, ranges, partitions and metric signatures independently reconcile. Every metric endpoint names at least one corresponding measured run. The report names unsupported axes and reports native draft acceptance for 157 pairs meeting matched mode, sample and prompt/output token count requirements. Dashboard linkage is a separate browser check. |

## Reproduction and interpretation

Run the read-only checks from the repository root against the [machine-readable pairs](configuration_impact_evidence.json). For each row, recompute `(after - before) * 100` for pass rate or `after - before` for other metrics. Group the listed pair IDs by the aggregate signature and partition, then recompute count, median, minimum and maximum. The [impact report](configuration_impact_report.md) and [CSV](configuration_impact_evidence.csv) present the same evidence. The paired results are descriptive. One smoke repeat cannot estimate repeat variance, and shared endpoints do not provide independent samples.

The replay semantic audit will use the archived model responses, including rejected and empty attempts, as they arrive.

## Fresh Round 1 receipt

The v2 smoke LLM archive now contains three stop-completed requests. Recomputed exact F0 and prompt hashes for each. Input token budgets were 25,465, 26,831 and 28,256 against the 61,439 limit. One of five proposals was accepted. Three referenced IDs absent from the submitted parent map and one selected a parent outside the feasible cohort. The accepted parent-4 draft_simple → ngram_simple proposal resolved 11.068733 ms/token and 0.50 pass fraction. Those are baseline facts, and the expected speed effect remains a hypothesis. In the unverified analysis, the first and third replies misstate 90.34 TPS as higher than the baseline near 119.5 TPS. The second reply correctly calls it lower. The exact resolver receipt does not certify ordinal claims in surrounding prose.

The historical archive hash check and tracked whitespace check also passed. The LLM decision record alone does not establish subsequent hardware measurement or dashboard rendering.

The current live archive independently reconciles all six feasible ranks, their scores, and the common incumbent score of 58.0457867881 using the branch Analyzer rows. No pairs were present in this first-round F0. The accepted LLM anchor's non-simulated benchmark `r-92f10469efb347189361c17b03549ed4` began at 12:06:53.579749Z after the 12:06:53.492835Z decision. Quality and package-energy receipts are `r-a0968ace859a4ee0a0ad91e6f1f1f99d` and `r-e9a81cf6c49e49b58371d0c48471c3be`. This verifies a complete v2 proposal-to-measurement slice while the full two-policy smoke finishes.

The read-only `.venv/bin/python reports/plan12c_final/verify_live.py` check passed after both branches finished. It verified the common baseline file hashes, resolver receipts and three completed direct-anchor benchmarks, as well as both independent confirmations. Both smoke arms evaluated nine novel candidates and selected the same development incumbent at 119.54 TPS and 50% pass rate. The measured confirmation pass rate was 70% for each. These results verify pipeline execution on the bounded smoke and do not establish policy superiority.

The [browser checks](browser.log) confirmed full analysis, preserved raw generation metadata, the Basic lineage and the report link from Resource & Impact. A4's Dashboard link is verified.

The [independent matched replay](replay-semantics.md) covers all six matched cases and 12 completed submissions. There is no replay-execution blocker. Proposal validity was tied at 3/5 on initial attempts. Across all attempts v1 accepted 5/9 and v2 accepted 5/7. Both produced false or confounded semantic claims. Scope-bound ID resolution and deterministic ranking are suitable to freeze with model conclusions visibly unverified. The initial clean-profile provenance and fitted-pair metadata observations remain limitations of the archived smoke record.
