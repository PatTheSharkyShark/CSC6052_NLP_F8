"""Verify real 12c decisions, measurements, and independent raw trace reconciliation."""
import csv
import hashlib
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import quantiles

from edgellm.analysis.feedback_evidence import evidence_error
from edgellm.core.planner import fingerprint
from edgellm.explorer.local_advisor import EvidenceParameterReply

root = Path(sys.argv[1])
snapshot = json.loads((root / "round0_snapshot.json").read_text())
comparison = json.loads((root / "comparison.json").read_text())
digest = lambda data: hashlib.sha256(data).hexdigest()
assert snapshot["legal_pool_size"] == 1728 and len(snapshot["seed_ids"]) == 9
cpu_seen, gpu_seen = set(), set()
for policy, outcome in comparison["policies"].items():
    arm = root / policy / root.name
    manifests = {p.parent.name: json.loads(p.read_text()) for p in arm.glob("runs/*/manifest.json")}
    assert outcome["final"]["status"] == "VALIDATED"
    assert all(manifests[run]["status"] == "COMPLETED" and not manifests[run]["simulated"]
               for run in outcome["final"]["confirmation_run_ids"])
    assert [row["round"] for row in outcome["trajectory"]] == [0, 1, 2]
    assert outcome["followups_evaluated"] <= 18 and outcome["candidates_evaluated"] <= 27
    for run, files in snapshot["raw_runs"].items():
        for name, expected in files.items():
            assert digest((arm / "runs" / run / name).read_bytes()) == expected
    candidate_round = {cid: 0 for cid in snapshot["seed_ids"]}
    for path in sorted((arm / "advisor_rounds").glob("[0-9][0-9].json")):
        decision = json.loads(path.read_text())
        number = int(path.stem)
        time = datetime.fromisoformat(decision["decided_at"])
        attempts = decision.get("requests", [])
        accepted = [event for event in decision["proposal_events"] if event["accepted"]]
        assert accepted and len(accepted) <= 2
        for event in accepted:
            cid = event["candidate_id"]
            assert cid not in candidate_round
            assert any(m["spec"]["candidate_id"] == cid and m["spec"]["profile"] == "benchmark"
                       and m["status"] == "COMPLETED" and not m["simulated"]
                       and datetime.fromisoformat(m["started_at"]) >= time for m in manifests.values())
        for attempt in attempts:
            payload = attempt["feedback"]
            assert attempt["guide_version"] == "1.0"
            assert digest(Path("advisor_prompt_guide.md").read_bytes()) == attempt["guide_sha256"]
            text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            assert digest(text.encode()) == attempt["f0_sha256"]
            assert digest((attempt["instruction"]+"\n"+text).encode()) == attempt["submitted_prompt_sha256"]
            for record in attempt["completions"]:
                if "parsed_response" not in record:
                    continue
                assert record["finish_reason"] == "stop"
                reply = EvidenceParameterReply.model_validate_json(record["raw_response"])
                assert reply.model_dump(mode="json") == record["parsed_response"]
                for proposal in reply.proposals:
                    if any(event["parent"] == proposal.parent and event["changes"] == proposal.changes
                           and event["rationale"] == proposal.rationale for event in accepted):
                        assert evidence_error(proposal, payload) is None
            for pair in payload["pair_evidence"]:
                assert all(candidate_round[cid] < number for cid in pair["candidate_ids"])
                for runs in pair["run_ids"]:
                    assert all(manifests[run]["spec"]["profile"] not in ("confirmation_quality", "confirmation_benchmark")
                               for run in runs)
                for row in pair["metrics"].values():
                    assert math.isclose(row["delta"], row["child"] - row["parent"], abs_tol=1e-9)
            for item in payload["measured_candidates"]:
                assert candidate_round[item["candidate_id"]] < number
                evidence = item.get("verified_resources")
                if not evidence:
                    continue
                run_id = evidence["run_id"]
                run = arm / "runs" / run_id
                manifest = manifests[run_id]
                assert manifest["spec"]["candidate_id"] == item["candidate_id"] and not manifest["simulated"]
                for capture in evidence.get("kernel_captures", []):
                    key = run_id, capture["device"], capture["source"]
                    if key in gpu_seen:
                        continue
                    assert capture["source"] in manifest["artifacts"].values()
                    with (run / capture["source"]).open() as source:
                        spans = [(int(r["Start_Timestamp"]), int(r["End_Timestamp"])) for r in csv.DictReader(source)
                                 if r["Agent_Id"] == capture["device"]]
                    spans = [(a, b) for a, b in spans if 0 <= a <= b]
                    durations = [b-a for a,b in spans]
                    assert len(spans) == capture["count"] == sum(r["count"] for r in capture["families"].values())
                    events = defaultdict(int)
                    for a, b in spans:
                        events[a] += 1
                        events[b] -= 1
                    total = active = 0
                    previous = min(events)
                    for timestamp, delta in sorted(events.items()):
                        if active:
                            total += timestamp - previous
                        active += delta
                        previous = timestamp
                    assert math.isclose(sum(durations)/1e6, capture["sum_ms"], abs_tol=1e-6)
                    assert math.isclose(total/1e6, capture["active_union_ms"], abs_tol=1e-6)
                    if len(durations) > 1:
                        percentiles = quantiles(durations, n=100, method="inclusive")
                        for pc in (10, 50, 90, 99):
                            assert math.isclose(percentiles[pc-1]/1000, capture["duration_us"][f"p{pc}"], abs_tol=1e-6)
                    assert capture["phase_status"] == "unavailable" and capture["phase_unknown_events"] == len(spans)
                    gpu_seen.add(key)
                for record in evidence.get("cpu", []):
                    summary = record.get("interval_summary", {})
                    if summary.get("ipc") is None or run_id in cpu_seen:
                        continue
                    assert record["pid"] == manifest["runtime"]["server_pid"]
                    assert manifest["runtime"]["offloaded_layers"][0] < manifest["runtime"]["offloaded_layers"][1]
                    assert record["source"] in manifest["artifacts"].values()
                    rows = defaultdict(dict)
                    with (run / record["source"]).open() as stream:
                        for r in csv.reader(stream):
                            if len(r) >= 6 and r[0] and not r[0].startswith("#"):
                                rows[float(r[0])][r[3]] = r
                    inst = cycles = clock = wall = 0
                    times = sorted(rows)
                    for start, end in zip(times, times[1:-1]):
                        data = rows[end]
                        i, c, t = (data[x] for x in ("instructions", "cycles", "task-clock"))
                        if i[4] == c[4] and i[5] == c[5] == "100.00" and int(i[4]) and not i[1].startswith("<") and not c[1].startswith("<") and float(c[1]):
                            inst += float(i[1])
                            cycles += float(c[1])
                        if t[5] == "100.00" and int(t[4]) and not t[1].startswith("<"):
                            clock += float(t[1])
                            wall += (end-start)*1000
                    assert (inst,cycles) == (summary["instructions"],summary["cycles"])
                    assert math.isclose(inst/cycles, summary["ipc"])
                    assert math.isclose(clock/wall, summary["delivered_core_equivalents"])
                    cpu_seen.add(run_id)
        assert len(decision["proposals"]) <= 9
        for proposal in decision["proposals"]:
            cid = "c-" + fingerprint(proposal["parameters"])
            assert cid not in candidate_round
            candidate_round[cid] = number
        print(policy, number, len(accepted), "accepted measured anchors")
assert cpu_seen and gpu_seen
print(len(cpu_seen), "attached CPU and", len(gpu_seen), "per-device GPU captures independently reconciled")
