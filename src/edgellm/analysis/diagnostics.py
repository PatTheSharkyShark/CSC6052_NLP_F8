import csv
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median, stdev


def _records(path: Path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _elapsed_ms(run_dir: Path) -> float | None:
    events = [json.loads(line) for line in (run_dir / "events.jsonl").read_text().splitlines()]
    starts = [event["timestamp_ns"] for event in events if event["event"] == "REQUEST_START"]
    ends = [event["timestamp_ns"] for event in events if event["event"] == "REQUEST_END"]
    return (ends[-1] - starts[0]) / 1_000_000 if starts and ends else None


def summarize_diagnostics(root: Path, diagnostic_ids: list[str], benchmark_ids: tuple[str, ...]) -> dict:
    if not diagnostic_ids:
        return {"status": "NOT_COLLECTED"}
    observed = {}
    availability = {}
    elapsed = []

    def measure(name, value, run_id):
        observed.setdefault(name, []).append((value, run_id))

    for run_id in diagnostic_ids:
        directory = root / run_id
        if (span := _elapsed_ms(directory)) is not None:
            elapsed.append(span)
        native = directory / "traces/native"
        for path in native.rglob("collector.json"):
            metadata = json.loads(path.read_text())
            availability.setdefault(metadata["tool"], []).append({
                "run_id": run_id, "status": metadata["availability"], "reason": metadata.get("reason"),
                "version": metadata.get("version"),
            })
        for glob, label in (("*_kernel_trace.csv", "kernel"), ("*_hip_api_trace.csv", "hip_api"),
                            ("*_memory_copy_trace.csv", "memory_copy")):
            files = list(native.rglob(glob))
            if not files:
                continue
            records = [row for path in files for row in _records(path)]
            measure(f"{label}_count", len(records), run_id)
            measure(f"{label}_duration_ms", sum(
                int(row["End_Timestamp"]) - int(row["Start_Timestamp"]) for row in records
            ) / 1_000_000, run_id)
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
                    measure("kernel_queue_gap_p50_ms", median(gaps), run_id)
        for path in native.rglob("*.db"):
            with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as database:
                schema = {column[1] for column in database.execute("PRAGMA table_info(rocpd_memory_copy)")}
                if "size" in schema:
                    size, = database.execute("SELECT SUM(size) FROM rocpd_memory_copy").fetchone()
                    if size is not None:
                        measure("explicit_memory_copy_bytes", size, run_id)
        for path in native.rglob("perf_stat.csv"):
            with path.open(encoding="utf-8", newline="") as stream:
                for row in csv.reader(stream):
                    if len(row) >= 3 and row[2] in {"cycles", "page-faults", "context-switches"} and row[0].isdigit():
                        measure("perf_" + row[2].replace("-", "_"), int(row[0]), run_id)
        samples = [json.loads(line) for line in (directory / "telemetry.jsonl").read_text().splitlines()]
        activity = [sample["value"] for sample in samples if sample["name"] == "gpu_activity"]
        if activity:
            measure("gpu_activity_peak_pct", max(activity), run_id)
    benchmark = [value for run_id in benchmark_ids if (value := _elapsed_ms(root / run_id)) is not None]
    return {
        "status": "COLLECTED", "repeats": len(diagnostic_ids), "evidence_run_ids": diagnostic_ids,
        "trace_availability": availability,
        "stream_overhead_ratio": median(elapsed) / median(benchmark) if elapsed and benchmark else None,
        "features": [{
            "signal": name, "median": median(value for value, _ in values),
            "stdev": stdev(value for value, _ in values) if len(values) > 1 else None,
            "evidence_run_ids": [run_id for _, run_id in values],
        } for name, values in sorted(observed.items())],
    }
