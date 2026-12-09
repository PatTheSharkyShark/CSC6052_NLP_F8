"""Audit raw native timings and draft counters, without joining profiler clocks."""
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
found = set()
for path in sorted(root.glob("**/runs/*/manifest.json")):
    manifest = json.loads(path.read_text())
    spec = manifest["spec"]
    if manifest["status"] != "COMPLETED" or manifest["simulated"] or spec["profile"] != "deep_profile":
        continue
    mode = spec["parameters"].get("decoding")
    if mode in found:
        continue
    outputs = [json.loads(line) for line in path.with_name("outputs.jsonl").read_text().splitlines()]
    events = [json.loads(line) for line in path.with_name("events.jsonl").read_text().splitlines()]
    for row in outputs:
        usage = row["native"]["usage"]
        t = row["native"]["timings"]
        assert t["prompt_ms"] > 0 and t["predicted_ms"] > 0
        assert t["prompt_n"] == usage["prompt_tokens"] and t["prompt_n"] > 0
        assert t["predicted_n"] == usage["completion_tokens"] and t["predicted_n"] > 0
        if mode != "standard":
            assert 0 <= t["draft_n_accepted"] <= t["draft_n"] and t["draft_n"] > 0
        boundaries = {e["event"]: e["timestamp_ns"] for e in events
                      if e.get("sample_id") == row["sample_id"] and e["clock"] == "monotonic"}
        assert boundaries["REQUEST_START"] < boundaries["REQUEST_END"]
        print(mode, path, row["sample_id"], usage["prompt_tokens"], usage["completion_tokens"],
              t["prompt_ms"], t["predicted_ms"], t.get("draft_n"), t.get("draft_n_accepted"))
        found.add(mode)
        break
assert {"standard", "draft_simple"} <= found, found
print("Native request timing/counters verified. GPU prefill/decode, target verify and rollback attribution unavailable without calibrated boundaries.")
