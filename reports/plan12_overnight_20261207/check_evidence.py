"""Check archived replay and smoke receipts, and export matched measured pairs."""
import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

import yaml

from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec
from edgellm.feedback_comparison import POLICIES, _protocol_fingerprint, _result

out = Path(__file__).resolve().parent
root = Path.cwd()
formal = root / "results/amd_feedback_10_weighted_v1"
smoke = root / "results/amd_plan12_smoke_20261207"


def read(path):
    return json.loads(path.read_text())


def payload(directory):
    content = (directory / "dashboard.html").read_text()
    return json.loads(re.search(r'<script id="archive-data" type="application/json">(.*?)</script>', content, re.S)[1])


def check_search_feedback(value):
    if isinstance(value, dict):
        assert value.get("split") not in {"held_out", "held-out", "confirmation"}
        assert not value.keys() & {"held_out", "held-out", "confirmation_metrics", "confirmation_run_ids"}
        for item in value.values():
            check_search_feedback(item)
    elif isinstance(value, list):
        for item in value:
            check_search_feedback(item)


replay = read(out / "replay/summary.json")
old = read(formal / "comparison.json")
snapshot = read(formal / "round0_snapshot.json")
for policy in POLICIES:
    branch = formal / policy / formal.name
    spec = ExperimentSpec.model_validate(yaml.safe_load((branch / "experiment.yaml").read_text())["experiment"])
    assert _protocol_fingerprint(spec) == snapshot["configuration_sha256"]
    assert _result(spec, branch, snapshot) == old["policies"][policy]
    assert replay["branches"][policy]["trajectory"] == old["policies"][policy]["trajectory"]
    for number, row in replay["branches"][policy]["rounds"].items():
        if decision := row.get("decision"):
            saved = read(branch / "advisor_rounds" / f"{int(number):02d}.json")
            check_search_feedback(decision["feedback"])
            for view, original in zip(decision.get("requests", []), saved.get("requests", []), strict=True):
                check_search_feedback(view["feedback"])
                assert view["archived_f0_sha256"] == fingerprint(original["feedback"])
                assert view.get("reply") == original.get("reply")
    print(policy, len(old["policies"][policy]["trajectory"]), "rounds replayed; archived scores, candidates and decisions match")
for leaf in ("index.json", "round_graph.json", "summary.json", "configuration_impact.json", "evidence_registry.json"):
    assert (out / "baseline" / leaf).read_bytes() == (out / "replay" / leaf).read_bytes(), leaf
for run_id, files in snapshot["raw_runs"].items():
    for branch in ("round0", *POLICIES):
        base = formal / branch / formal.name / "runs" / run_id
        for name, digest in files.items():
            assert hashlib.sha256((base / name).read_bytes()).hexdigest() == digest
print("Round 0 raw hashes agree for baseline and both arms:", len(snapshot["raw_runs"]), "runs")


def dispatch_check(directory):
    data = payload(directory)
    total = 0
    for window in data["windows"].values():
        for row in window["dispatches"]:
            raw = directory / unquote(row["source"])
            with raw.open() as stream:
                spans = [(int(e["Start_Timestamp"]), int(e["End_Timestamp"])) for e in csv.DictReader(stream)]
            assert all(0 <= a <= b for a, b in spans)
            capture = row["capture"]
            actual_ns = sum(b - a for a, b in spans)
            assert capture["dispatch_count"] == len(spans)
            assert sum(x["count"] for x in capture["families"].values()) == len(spans)
            assert capture["duration_sum_ns"] == actual_ns
            assert sum(x["duration_sum_ns"] for x in capture["families"].values()) == actual_ns
            events = sorted([(a, 1) for a, b in spans if a < b] + [(b, -1) for a, b in spans if a < b])
            union = count = previous = 0
            for now, change in events:
                union += now - previous if count else 0
                count += change
                previous = now
            assert math.isclose(capture["active_union_ms"], union / 1e6)
            assert row["request"] is None
            print(data["archive"], window["run_id"], len(spans), "dispatches", actual_ns, "ns sum", union, "ns union", row["source"])
            total += len(spans)
    assert total > 0
    return data


dispatch_check(out / "replay")
smoke_data = dispatch_check(out / "smoke-dashboard")
arm = smoke_data["branches"]["archive"]
assert Counter(run["profile"] for run in arm["runs"].values()) == {"benchmark": 2, "quality": 2, "deep_profile": 2, "package_energy": 2}
for run in arm["runs"].values():
    assert run["status"] == "COMPLETED" and run["simulation"] is False
    if run["profile"] != "quality":
        assert len(run["requests"]) == 1 and run["requests"][0]["input_tokens"] == 512
        assert run["requests"][0]["output_tokens"] == 256

for window in smoke_data["windows"].values():
    if window["profile"] == "deep_profile":
        run = arm["runs"][window["run_id"]]
        assert run["receipts"]["rocm_trace"]["availability"] == "COLLECTED"
        assert window["process"]["memory"]
        partial = run["runtime"]["offloaded_layers"] == [12, 25]
        assert bool(window["process"]["perf"]) == partial
        if partial:
            receipt = window["process"]["perf"][0]
            assert receipt["pid"] == run["runtime"]["server_pid"]
            assert receipt["scope"] == "attached_server_process"
            assert any(row["counter"] == "cycles" and row["value"] > 0 for row in receipt["counters"])
        print("Diagnostic", window["run_id"], run["runtime"]["offloaded_layers"], "RSS/PSS snapshot", "perf counters" if partial else "perf gated off")
    if window["profile"] == "package_energy":
        run = arm["runs"][window["run_id"]]
        run_dir = smoke / "runs" / window["run_id"]
        events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
        start, end = (next(row["timestamp_ns"] for row in events if row["event"] == label)
                      for label in ("REQUEST_START", "REQUEST_END"))
        samples = [json.loads(line) for line in (run_dir / "telemetry.jsonl").read_text().splitlines()]
        assert samples[0]["timestamp_ns"] <= start < end <= samples[-1]["timestamp_ns"]
        assert all((s["clock"], s["domain"], s["unit"]) == ("monotonic", "apu_package", "W") for s in samples)
        interval = run["receipts"]["package_power"]["interval_s"]
        total = 0
        gaps = []
        for a, b in zip(samples, samples[1:]):
            ts, te = a["timestamp_ns"], b["timestamp_ns"]
            left, right = max(start, ts), min(end, te)
            if left >= right:
                continue
            gaps.append(te - ts)
            p0, p1 = a["value"], b["value"]
            slope = (p1 - p0) / (te - ts)
            total += (p0 * (right - left) + slope * ((right - ts)**2 - (left - ts)**2) / 2) / 1e9
        assert max(gaps) <= 4e9 * interval
        energies = {x["metric"]: x["value"] for x in window["energy"]}
        assert math.isclose(total, energies["package_energy_j"], rel_tol=1e-12)
        assert math.isclose(total * 100 / run["requests"][0]["output_tokens"], energies["package_j_per_100_tokens"])
        print("Energy", window["run_id"], f"{total:.6f} J", f"{energies['package_j_per_100_tokens']:.6f} J/100 tokens",
              f"bracketed maximum gap {max(gaps)/1e6:.1f} ms")

fields = ["axis", "pair", "from", "to", "metric", "baseline", "current", "delta", "relative_pct", "unit",
          "before_run_ids", "after_run_ids", "before_n", "after_n", "before_tpot_stdev", "after_tpot_stdev",
          "before_passes", "before_eligible", "after_passes", "after_eligible"]
units = {"overall_pass_rate": "fraction", "tpot_ms": "ms/token", "ttft_ms": "ms",
         "package_j_per_100_tokens": "J/100 tokens", "decode_tps": "tokens/s"}
groups = {"overall_pass_rate": "Development quality", "package_j_per_100_tokens": "Package energy"}
pairs = read(out / "replay/configuration_impact.json")
with (out / "paired_comparison.csv").open("w", newline="") as stream:
    writer = csv.writer(stream)
    writer.writerow(fields)
    recorded = 0
    for axis, records in sorted(pairs["pairs"].items()):
        for pair in records:
            refs = [pairs["endpoints"][key] for key in pair["configurations"]]
            a, b = [replay["branches"][ref["branch"]]["candidates"][ref["candidate"]] for ref in refs]
            assert {k for k in a["parameters"] if a["parameters"][k] != b["parameters"][k]} == {axis}
            for metric, delta in sorted(pair["delta"].items()):
                x, y = a["metrics"][metric], b["metrics"][metric]
                assert a["partition"] == b["partition"] and a["signatures"][metric] == b["signatures"][metric]
                assert round(y - x, 6) == delta
                runs = [ref["run_groups"][groups.get(metric, "Clean benchmark")] for ref in refs]
                writer.writerow([axis, pair["id"], pair["from"], pair["to"], metric, x, y, delta,
                                 (y - x) * 100 / x if x else None, units[metric],
                                 *(" ".join(ids) for ids in runs), *(len(ids) for ids in runs),
                                 *pair["repeat_tpot_stdev"],
                                 *(trial["quality"].get(k) for trial in (a, b) for k in ("passed_count", "eligible_count"))])
                recorded += 1
print("Verified single-axis pairs", {key: len(value) for key, value in pairs["pairs"].items()}, recorded, "metric rows")
