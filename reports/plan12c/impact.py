"""Export complete branch-local pair evidence from both completed archives."""
import json
import sys
from collections import Counter
from pathlib import Path

from edgellm.analysis.feedback_evidence import single_axis_pairs
from edgellm.core.schema import FeedbackSummary

root = Path(sys.argv[1])
report = json.loads((root / "comparison.json").read_text())
assert len(report["policies"]) == 2
records = {}
for policy, outcome in report["policies"].items():
    assert outcome["final"]["status"] == "VALIDATED"
    path = root / policy / root.name / "analysis/feedback.json"
    feedback = FeedbackSummary.model_validate_json(path.read_bytes())
    trials = [trial for trial in feedback.trials if trial.status == "COMPLETED" and not trial.missing.get("profiles")]
    records[policy] = list(single_axis_pairs(trials, {trial.candidate_id: trial.candidate_id for trial in trials}))
out = Path(__file__).resolve().parent
(out / "configuration_impact_pairs.json").write_text(json.dumps(records, indent=2) + "\n")
body = ["# 12c Configuration Impact Report", "",
        "Each comparison is branch-local and changes one axis. Matching comparison partitions and metric signatures "
        "are required. The records include endpoints, units, measured values and child-minus-parent deltas.", "",
        "| Policy | Axis | Comparable pairs |", "|---|---|---:|"]
for policy, pairs in records.items():
    for axis, total in sorted(Counter(row["axis"] for row in pairs).items()):
        body.append(f"| {policy} | {axis} | {total} |")
    if not pairs:
        body.append(f"| {policy} | No matched axis | 0 |")
body.extend(["", "These are descriptive smoke observations. Shared seeds can recur across branches and candidates can recur "
             "across pairs. One repeat supplies no repeat variance estimate. No GPU or CPU phase attribution was inferred.", "",
             "[Full pairs and run references](configuration_impact_pairs.json)"])
(out / "configuration_impact_report.md").write_text("\n".join(body) + "\n")
