"""Produce effect sizes from two frozen, separately qualified cohorts."""
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from edgellm.analysis.feedback_evidence import METRIC_UNITS, single_axis_pairs
from edgellm.core.schema import ExperimentSpec, FeedbackSummary

out = Path(__file__).resolve().parent
historical = out.parent / "plan12b/historical-replay"
recent = Path("results/amd_feedback_plan12c_v2")
read = lambda path: json.loads(path.read_text())
spec = ExperimentSpec.from_file(Path("configs/experiments/feedback_12c.yaml"))
orders = dict(spec.matrix)
orders["quantization"] = ("Q8_0", "Q4_K_M", "IQ2_XS")

impact = read(historical / "configuration_impact.json")
summary = read(historical / "summary.json")
records = []
unique = set()
raw_counts = Counter()
units = {**METRIC_UNITS, "native_draft_acceptance_rate": "fraction"}

def speculative_pair(left_parameters, right_parameters, left_diagnostics, right_diagnostics):
    mode = left_parameters.get("decoding")
    if mode not in ("draft_simple","ngram_simple") or right_parameters.get("decoding") != mode:
        return None
    aligned = []
    for diagnostics in (left_diagnostics, right_diagnostics):
        samples, ratios = [], []
        for row in diagnostics.get("requests", []):
            timings = row.get("http_timings") or {}
            drafted, accepted = timings.get("draft_n"), timings.get("draft_n_accepted")
            if type(drafted) is not int or type(accepted) is not int or not 0 <= accepted <= drafted or not drafted:
                return None
            samples.append((row["sample_id"],timings.get("prompt_n"),timings.get("predicted_n")))
            ratios.append(accepted / drafted)
        if not ratios:
            return None
        aligned.append((sorted(samples),median(ratios)))
    if aligned[0][0] != aligned[1][0]:
        return None
    return (aligned[0][1],aligned[1][1]), ("fraction","native_request","same_decoding_mode",mode)

def store(cohort, axis, endpoints, signature, partition, metrics):
    raw_counts[cohort] += 1
    rows = list(endpoints)
    if orders[axis].index(rows[0]["value"]) > orders[axis].index(rows[1]["value"]):
        rows.reverse()
        metrics = {name: (right,left) for name,(left,right) in metrics.items()}
    key = cohort, axis, tuple(tuple(sorted(row["measurement_runs"])) for row in rows)
    if key in unique:
        return
    unique.add(key)
    observations = {}
    for metric, (before, after) in metrics.items():
        observations[metric] = {
            "before": before, "after": after,
            "delta": (after-before)*(100 if metric == "overall_pass_rate" else 1),
            "unit": "pp" if metric == "overall_pass_rate" else units[metric],
            "relative_delta": (after-before)/abs(before) if before else None,
            "measurement_signature": signature[metric],
        }
    records.append({"id": f"pair-{len(records)+1:04}", "cohort": cohort, "axis": axis,
                    "from": rows[0]["value"], "to": rows[1]["value"],
                    "partition": partition, "endpoints": rows, "metrics": observations})

for axis, pairs in impact["pairs"].items():
    for pair in pairs:
        endpoints = [impact["endpoints"][key] for key in pair["configurations"]]
        rows = [summary["branches"][row["branch"]]["candidates"][row["candidate"]] for row in endpoints]
        a,b = rows
        assert a["valid"] and b["valid"] and a["partition"] == b["partition"]
        assert {key for key in a["parameters"] if a["parameters"][key] != b["parameters"][key]} == {axis}
        metrics = {}
        for metric, delta in pair["delta"].items():
            assert a["signatures"][metric] == b["signatures"][metric]
            values = a["metrics"][metric], b["metrics"][metric]
            assert round(values[1]-values[0], 6) == delta
            metrics[metric] = values
        refs = [{"candidate_id": endpoint["candidate"], "branch": endpoint["branch"],
                 "value": row["parameters"][axis], "measurement_runs": endpoint["run_groups"]["Clean benchmark"],
                 "profiles": endpoint["run_groups"], "quality_count": row["quality"].get("eligible_count"),
                 "tpot_stdev_ms": row["metrics"].get("tpot_ms_stdev")}
                for endpoint,row in zip(endpoints,rows)]
        signatures = dict(a["signatures"])
        if match := speculative_pair(a["parameters"], b["parameters"], a["diagnostics"], b["diagnostics"]):
            metrics["native_draft_acceptance_rate"], signatures["native_draft_acceptance_rate"] = match
        store("historical_formal", axis, refs, signatures, a["partition"], metrics)

for branch, expected in (("llm_guided_search",40), ("heuristic_local_search",43)):
    path = recent / branch / recent.name / "analysis/feedback.json"
    assert read(recent / "comparison.json")["policies"][branch]["final"]["status"] == "VALIDATED"
    trials = [row for row in FeedbackSummary.model_validate_json(path.read_bytes()).trials
              if row.status == "COMPLETED" and not row.missing.get("profiles")]
    by_id = {row.candidate_id: row for row in trials}
    pairs = list(single_axis_pairs(trials, {row.candidate_id: row.candidate_id for row in trials}))
    assert len(pairs) == expected, (branch,len(pairs))
    for pair in pairs:
        a,b = (by_id[cid] for cid in pair["candidate_ids"])
        refs = [{"candidate_id": row.candidate_id, "branch": branch, "value": row.parameters[pair["axis"]],
                 "measurement_runs": row.run_ids, "quality_count": row.quality.get("eligible_count"),
                 "profiles": {"Clean benchmark": row.run_ids, "Development quality": [row.quality.get("evidence_run_id")],
                              "Package energy": row.diagnostics.get("energy", {}).get("evidence_run_ids", []),
                              "Independent diagnostics": row.diagnostics.get("evidence_run_ids", [])},
                 "tpot_stdev_ms": row.metrics.get("tpot_ms_stdev")} for row in (a,b)]
        metrics = {name:(row["parent"],row["child"]) for name,row in pair["metrics"].items()}
        signatures = dict(a.metric_signatures)
        if match := speculative_pair(a.parameters, b.parameters, a.diagnostics, b.diagnostics):
            metrics["native_draft_acceptance_rate"], signatures["native_draft_acceptance_rate"] = match
        store("12c_smoke",pair["axis"],refs,signatures,a.partition,metrics)
assert raw_counts == {"historical_formal":287, "12c_smoke":83}

groups = defaultdict(list)
for row in records:
    for metric, measurement in row["metrics"].items():
        key = (row["cohort"], row["axis"], str(row["from"]), str(row["to"]), metric,
               row["partition"], json.dumps(measurement["measurement_signature"]), measurement["unit"])
        groups[key].append((row["id"],measurement["delta"]))
header = ("cohort","axis","from","to","metric","partition","signature","unit","n","median_delta","min_delta","max_delta","pair_ids")
aggregates = []
for key, entries in sorted(groups.items()):
    ids, values = zip(*entries)
    aggregates.append(dict(zip(header, (*key,len(values),median(values),min(values),max(values)," ".join(ids)))))
(out / "configuration_impact_evidence.json").write_text(json.dumps({"input_counts":dict(raw_counts),
     "pairs":records,"aggregates":aggregates},indent=2)+"\n")
with (out / "configuration_impact_evidence.csv").open("w",newline="") as stream:
    writer = csv.DictWriter(stream,header)
    writer.writeheader()
    writer.writerows(aggregates)
counts = Counter((row["cohort"],row["axis"]) for row in records)
md = ["# Deterministic Configuration Impact Report","",
      f"Validated 287 historical and 40/43 12c LLM/Basic input pairs. Kept {len(records)} unique measured pairs.",
      "Pooled smoke views count common measurements once and retain independent branch runs. Deltas are canonical target minus baseline. "
      "Measurement signatures and partitions remain separate. Quality deltas are percentage points.","",
      "| Axis | Historical pairs | 12c smoke pairs |","|---|---:|---:|"]
for axis in orders:
    md.append(f"| {axis} | {counts['historical_formal',axis] or 'Insufficient'} | {counts['12c_smoke',axis] or 'Insufficient'} |")
md += ["","| Cohort | Axis | Transition | Metric | n | Median delta | Min to max |",
       "|---|---|---|---|---:|---:|---:|"]
for row in aggregates:
    md.append(f"| {row['cohort']} | {row['axis']} | {row['from']} → {row['to']} | {row['metric']} ({row['unit']}) | "
              f"{row['n']} | {row['median_delta']:+.4f} | {row['min_delta']:+.4f} to {row['max_delta']:+.4f} |")
md.extend(["", "## Quality, speed and energy trade-offs", ""])
for cohort in ("historical_formal", "12c_smoke"):
    candidates = [row for row in aggregates if row["cohort"] == cohort
                  and row["axis"] == "quantization" and row["metric"] == "overall_pass_rate"]
    quality = max(candidates, key=lambda row: row["n"], default=None)
    if quality is None:
        continue
    transition = [row for row in aggregates if all(row[key] == quality[key]
                  for key in ("cohort", "axis", "from", "to", "partition"))
                  and row["metric"] in ("overall_pass_rate", "tpot_ms", "package_j_per_100_tokens")]
    observations = ", ".join(f"{row['metric']} {row['median_delta']:+.4f} {row['unit']} "
                             f"across {row['n']} comparable pairs" for row in transition)
    md.append(f"- **{cohort}**, {quality['from']} → {quality['to']}. Median changes were {observations}.")
md += ["","A negative TPOT or energy delta can accompany a quality loss. Read the corresponding quality row for the same transition. "
        "These are descriptive paired effects. Shared endpoints are not independent samples, and one repeat has no variability estimate. "
        "Missing measurements have no delta. Native speculative acceptance compares per-request median accepted/drafted ratios "
        "only within the same speculative mode with matched sample IDs and prompt/output lengths. Standard has no draft acceptance "
        "denominator. GPU phase effects are unavailable without calibrated boundaries.",
        "", "[Pair endpoints and measurement references](configuration_impact_evidence.json) · [Aggregate CSV](configuration_impact_evidence.csv)"]
(out/"configuration_impact_report.md").write_text("\n".join(md)+"\n")
