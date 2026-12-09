"""Report measured, signature-matched differences from the existing archive."""
import csv
import json
from collections import defaultdict
from pathlib import Path
from statistics import median

pack = Path(__file__).resolve().parent
source = pack / "historical-replay"
impact = json.loads((source / "configuration_impact.json").read_text())
archive = json.loads((source / "summary.json").read_text())
groups = defaultdict(list)
refs = defaultdict(set)
for axis, pairs in impact["pairs"].items():
    for pair in pairs:
        endpoints = [impact["endpoints"][key] for key in pair["configurations"]]
        candidates = [archive["branches"][x["branch"]]["candidates"][x["candidate"]] for x in endpoints]
        left, right = candidates
        assert left["valid"] and right["valid"] and left["partition"] == right["partition"]
        assert {k for k in left["parameters"] if left["parameters"][k] != right["parameters"][k]} == {axis}
        for metric, delta in pair["delta"].items():
            assert left["signatures"][metric] and left["signatures"][metric] == right["signatures"][metric]
            assert round(right["metrics"][metric] - left["metrics"][metric], 6) == delta
            key = axis, str(pair["from"]), str(pair["to"]), metric
            groups[key].append(delta)
            refs[key].add(pair["id"])
assert sum(len(x) for x in impact["pairs"].values()) == 287
with (pack / "configuration-impact.csv").open("w") as stream:
    writer = csv.writer(stream)
    writer.writerow(["axis", "from", "to", "metric", "pairs", "median_delta", "min_delta", "max_delta", "pair_ids"])
    for key, values in sorted(groups.items()):
        writer.writerow([*key, len(values), median(values), min(values), max(values), " ".join(sorted(refs[key]))])
lines = ["# Configuration impact report", "", "Validated 287 measured single-axis pairs and 1,435 metric deltas.",
         "Deltas are target minus baseline. Rates are fractions, TPOT uses ms/token, and energy uses J/100 tokens.",
         "Pairs share the archived evaluation partition and matching metric signatures. Repeated configurations can occur in multiple pairs.",
         "These descriptive differences do not establish independent effects or significance.",
         "Flash Attention has no comparable pair. Uncalibrated GPU stage intersections are excluded.",
         "", "| Axis | From | To | Metric | Pairs | Median delta | Range |", "|---|---|---|---|---:|---:|---|"]
for key, values in sorted(groups.items()):
    if key[-1] in {"overall_pass_rate", "tpot_ms", "package_j_per_100_tokens"}:
        lines.append("| " + " | ".join([*key, str(len(values)), f"{median(values):+.4f}", f"{min(values):+.4f} to {max(values):+.4f}"]) + " |")
lines += ["", "[Directional aggregate and pair IDs](configuration-impact.csv) · "
          "[Pair-level values and raw run IDs](../plan12_overnight_20261207/paired_comparison.csv) · "
          "[Source impact projection](../plan12_overnight_20261207/replay/configuration_impact.json)"]
(pack / "configuration-impact.md").write_text("\n".join(lines) + "\n")
