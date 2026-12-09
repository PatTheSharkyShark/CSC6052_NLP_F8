"""Reconcile historic ROCprof CSV using an independent endpoint sweep."""
import csv
import json
from collections import Counter
from math import isclose
from pathlib import Path
from statistics import quantiles

from edgellm.analysis.dispatch import capture_dispatch_evidence

arm = Path("results/amd_feedback_advisor_analysis_v2/llm_guided_search/amd_feedback_advisor_analysis_v2")
decision = json.loads((arm / "advisor_rounds/01.json").read_text())
request = decision["requests"][0]
for parent in request["feedback"]["measured_candidates"]:
    evidence = parent.get("verified_resources", {})
    for capture in evidence.get("kernel_captures", []):
        path = arm / "runs" / evidence["run_id"] / capture["source"]
        derived = list(capture_dispatch_evidence(path))
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        for device in derived:
            edges = Counter()
            delays = []
            for event in rows:
                if event["Agent_Id"] != device["device"]:
                    continue
                start, end = int(event["Start_Timestamp"]), int(event["End_Timestamp"])
                if 0 <= start <= end:
                    edges[start] += 1
                    edges[end] -= 1
                    delays.append(end-start)
            end = min(edges)
            depth = union = 0
            for x, count in sorted(edges.items()):
                if depth:
                    union += x-end
                depth += count
                end = x
            assert len(delays) == device["count"]
            assert isclose(sum(delays)/1e6, device["sum_ms"], abs_tol=1e-6)
            assert isclose(union/1e6, device["active_union_ms"], abs_tol=1e-6)
            quantile = quantiles(delays, n=100, method="inclusive")
            for pc in (10, 50, 90, 99):
                assert isclose(quantile[pc-1]/1000, device["duration_us"][f"p{pc}"], abs_tol=1e-6)
            print(path, device["device"], device["count"], device["sum_ms"],
                  device["active_union_ms"], device["duration_us"])
        assert sum(row["count"] for row in derived) == capture["count"]
        assert isclose(sum(row["sum_ms"] for row in derived), capture["sum_ms"], abs_tol=.001)
