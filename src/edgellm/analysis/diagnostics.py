import csv
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median, stdev

from edgellm.analysis.speculative_trace import native_requests, request_windows, window_summary


def _records(path: Path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _elapsed_ms(run_dir: Path) -> float | None:
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    starts = [event["timestamp_ns"] for event in events if event["event"] == "REQUEST_START"]
    ends = [event["timestamp_ns"] for event in events if event["event"] == "REQUEST_END"]
    return (ends[-1] - starts[0]) / 1_000_000 if starts and ends else None


def rocprof_evidence(directory, windows=None, stages=None):
    retained = directory / "rocprof_summary.json"
    if retained.is_file():
        return json.loads(retained.read_text())
    if stages is None:
        events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines()]
        windows = request_windows(events)
        stages = native_requests(directory, windows)
    native = directory / "traces/native"
    features = []

    def measure(name, value):
        features.append((name, value))

    for glob, label in (("*_kernel_trace.csv", "kernel"), ("*_hip_api_trace.csv", "hip_api"),
                        ("*_memory_copy_trace.csv", "memory_copy")):
        files = list(native.rglob(glob))
        if not files:
            continue
        records = [row for path in files for row in _records(path)]
        intervals = [(int(row["Start_Timestamp"]), int(row["End_Timestamp"])) for row in records]
        measure(f"{label}_count", len(records))
        measure(f"{label}_duration_ms", sum(end - start for start, end in intervals) / 1e6)
        if label == "hip_api":
            sync = [span for row, span in zip(records, intervals, strict=True)
                    if "Synchronize" in row.get("Function", "")]
        for sample, stage in stages.items():
            start, first_token, end = windows[sample]
            if window := window_summary(intervals, start, end):
                aligned = stage.setdefault("rocprof_windows", {})
                aligned[label] = {"request": window, "post_first_token":
                                  window_summary(intervals, first_token, end) if first_token else None}
                if label == "hip_api":
                    aligned["hip_sync"] = {"request": window_summary(sync, start, end), "post_first_token":
                                           window_summary(sync, first_token, end) if first_token else None}
        if label == "kernel":
            queues = defaultdict(list)
            for row in records:
                queues[(row["Agent_Id"], row["Queue_Id"])].append(
                    (int(row["Start_Timestamp"]), int(row["End_Timestamp"]))
                )
            gaps = []
            for intervals in queues.values():
                previous_end = None
                for start, end in sorted(intervals):
                    if previous_end is not None and start > previous_end:
                        gaps.append((start - previous_end) / 1_000_000)
                    previous_end = max(end, previous_end or end)
            if gaps:
                measure("kernel_queue_gap_p50_ms", median(gaps))
    for path in native.rglob("*.db"):
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as database:
            schema = {column[1] for column in database.execute("PRAGMA table_info(rocpd_memory_copy)")}
            if "size" in schema:
                size, = database.execute("SELECT SUM(size) FROM rocpd_memory_copy").fetchone()
                if size is not None:
                    measure("explicit_memory_copy_bytes", size)
    return {"features": features, "windows": {sample: stage["rocprof_windows"] for sample, stage in stages.items()
                                             if stage.get("rocprof_windows")}}


def summarize_diagnostics(root: Path, diagnostic_ids: list[str], benchmark_ids: tuple[str, ...]) -> dict:
    if not diagnostic_ids:
        return {"status": "NOT_COLLECTED"}
    observed = {}
    availability = {}
    elapsed = []
    requests = []

    def measure(name, value, run_id):
        observed.setdefault(name, []).append((value, run_id))

    for run_id in diagnostic_ids:
        directory = root / run_id
        events = [json.loads(line) for line in (directory / "events.jsonl").read_text().splitlines()]
        windows = request_windows(events)
        stages = native_requests(directory, windows)
        if (span := _elapsed_ms(directory)) is not None:
            elapsed.append(span)
        native = directory / "traces/native"
        for path in native.rglob("collector.json"):
            metadata = json.loads(path.read_text())
            availability.setdefault(metadata["tool"], []).append({
                "run_id": run_id, "status": metadata["availability"], "reason": metadata.get("reason"),
                "version": metadata.get("version"),
            })
        rocprof = rocprof_evidence(directory, windows, stages)
        for name, value in rocprof["features"]:
            measure(name, value, run_id)
        for sample, aligned in rocprof["windows"].items():
            stages[sample]["rocprof_windows"] = aligned
        for path in native.rglob("perf_stat.csv"):
            with path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 3 and row[2] in {"cycles", "page-faults", "context-switches"} and row[0].isdigit():
                        measure("perf_" + row[2].replace("-", "_"), int(row[0]), run_id)
        for path in native.rglob("perf_samples.txt"):
            metadata = json.loads(path.with_name("collector.json").read_text())
            if metadata.get("sample_clock") != "monotonic":
                continue
            samples_ns = []
            for line in path.read_text().splitlines():
                match = re.search(r"\bllama-server\s+\d+/\d+\s+(\d+)\.(\d{9}):", line)
                if match:
                    samples_ns.append(int(match[1]) * 1_000_000_000 + int(match[2]))
            for stage in stages.values():
                start, first, end = stage["request_window_ns"]
                stage["perf_cpu_clock_samples"] = {
                    "request": sum(start <= sample <= end for sample in samples_ns),
                    "post_first_token": sum(first <= sample <= end for sample in samples_ns) if first else None,
                }
        samples = [json.loads(line) for line in (directory / "telemetry.jsonl").read_text().splitlines()]
        activity = [sample["value"] for sample in samples if sample["name"] == "gpu_activity"]
        if activity:
            measure("gpu_activity_peak_pct", max(activity), run_id)
        for sample, stage in stages.items():
            if draft := stage.get("draft_side_log"):
                measure("native_draft_generation_ms", draft["delta"]["draft_generation_ms"], run_id)
            requests.append({"run_id": run_id, "sample_id": sample, **stage})
    benchmark = [value for run_id in benchmark_ids if (value := _elapsed_ms(root / run_id)) is not None]
    return {
        "status": "COLLECTED", "repeats": len(diagnostic_ids), "evidence_run_ids": list(diagnostic_ids),
        "trace_availability": availability,
        "requests": requests,
        "stream_overhead_ratio": median(elapsed) / median(benchmark) if elapsed and benchmark else None,
        "features": [{
            "signal": name, "median": median(value for value, _ in values),
            "stdev": stdev(value for value, _ in values) if len(values) > 1 else None,
            "evidence_run_ids": [run_id for _, run_id in values],
        } for name, values in sorted(observed.items())],
    }
