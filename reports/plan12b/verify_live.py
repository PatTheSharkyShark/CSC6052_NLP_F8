"""Verify fresh live comparison against its archived prompts, proposals and run receipts."""
import json
import sys
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from edgellm.analysis.resources import _feedback_capture

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("results/amd_feedback_12b_verified_v2")
snapshot = json.loads((root / "round0_snapshot.json").read_text())
report = json.loads((root / "comparison.json").read_text())
assert set(report["policies"]) == {"llm_guided_search", "heuristic_local_search"}
cpu_receipts = set()
memory_receipts = set()
for policy, outcome in report["policies"].items():
    arm = root / policy / root.name
    assert len(outcome["trajectory"]) == 3, (policy, outcome["stop_reason"])
    assert outcome["candidates_evaluated"] <= len(snapshot["seed_ids"]) + 18
    for run, files in snapshot["raw_runs"].items():
        for name, digest in files.items():
            assert sha256((arm / "runs" / run / name).read_bytes()).hexdigest() == digest
    manifests = [json.loads(path.read_text()) for path in arm.glob("runs/*/manifest.json")]
    assert len({m["spec"]["candidate_id"] for m in manifests} - set(snapshot["seed_ids"])) <= 18
    rounds = sorted((arm / "advisor_rounds").glob("*.json"))
    assert len(rounds) == 2
    for path in rounds:
        decision = json.loads(path.read_text())
        accepted = {item["candidate_id"] for item in decision["proposal_events"] if item["accepted"]}
        assert accepted
        assert all(any(m["spec"]["candidate_id"] == cid and m["spec"]["profile"] == "benchmark"
                       and m["status"] == "COMPLETED" and not m["simulated"]
                       and datetime.fromisoformat(m["started_at"]).timestamp() >= path.stat().st_mtime - 0.01
                       for m in manifests) for cid in accepted)
        if policy == "llm_guided_search":
            replies = [attempt for attempt in decision["requests"] if attempt.get("reply", {}).get("proposals")]
            assert replies
            for attempt in decision["requests"]:
                if not attempt.get("reply", {}).get("proposals"):
                    continue
                prompt = attempt["instruction"] + "\n" + json.dumps(attempt["feedback"], ensure_ascii=False, separators=(",", ":"))
                assert sha256(prompt.encode()).hexdigest() == attempt["submitted_prompt_sha256"]
            resource_rows = [item["verified_resources"] for attempt in decision["requests"]
                             if attempt.get("reply", {}).get("proposals")
                             for item in attempt["feedback"]["measured_candidates"] if item.get("verified_resources")]
            assert resource_rows and any(row.get("kernel_captures") for row in resource_rows)
            assert any(row.get("memory") for row in resource_rows)
            for row in resource_rows:
                manifest = next(m for m in manifests if m["run_id"] == row["run_id"])
                run = arm / "runs" / row["run_id"]
                assert row == _feedback_capture(run, manifest["spec"]["candidate_id"])
                for capture in row.get("kernel_captures", ()):
                    assert capture["source"] in manifest["artifacts"].values()
                    assert (run / capture["source"]).is_file()
                for memory in row.get("memory", ()):
                    assert memory["source"] in manifest["artifacts"].values()
                    observations = [json.loads(line) for line in (run / memory["source"]).read_text().splitlines()]
                    assert {k: v for k, v in memory.items() if k != "source"} in observations
                    if any(reading["bytes"] > 0 for reading in memory["metrics"].values()):
                        memory_receipts.add(row["run_id"])
                for block in row.get("cpu", ()):
                    if any(counter["value"] is not None for counter in block["counters"]):
                        assert block["source"] in manifest["artifacts"].values()
                        assert (run / block["source"]).is_file()
                        assert block["pid"] == manifest["runtime"]["server_pid"]
                        assert manifest["runtime"]["offloaded_layers"][0] < manifest["runtime"]["offloaded_layers"][1]
                        cpu_receipts.add(row["run_id"])
            for event in decision["proposal_events"]:
                if event["accepted"]:
                    print(policy, path.stem, event["candidate_id"], event.get("rationale"))
            print(policy, path.stem, "sent diagnostic receipts", len(resource_rows))
        print(policy, path.stem, "measured accepted anchors", len(accepted))

assert cpu_receipts, "No verified CPU counters in a submitted live proposal prompt"
print("CPU counter evidence sent", sorted(cpu_receipts))
assert memory_receipts, "No measured process memory in a submitted prompt"
