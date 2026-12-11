import json
import re
from pathlib import Path


_STATISTICS = re.compile(
    r"statistics\s+([\w-]+): #calls\(b,g,a\) =\s*(\d+)\s+(\d+)\s+(\d+),"
    r" #gen drafts =\s*(\d+), #acc drafts =\s*(\d+), #gen tokens =\s*(\d+),"
    r" #acc tokens =\s*(\d+).*dur\(b,g,a\) = ([\d.]+), ([\d.]+), ([\d.]+) ms",
)
_STAT_FIELDS = ("refresh_calls", "generation_calls", "update_calls", "drafts_generated",
                "drafts_accepted", "tokens_generated", "tokens_accepted",
                "refresh_ms", "draft_generation_ms", "draft_state_update_ms")


def request_windows(events):
    by_sample = {}
    for event in events:
        if event["clock"] != "monotonic" or event.get("sample_id") is None:
            continue
        by_sample.setdefault(event["sample_id"], {})[event["event"]] = event["timestamp_ns"]
    return {sample: (stamps["REQUEST_START"], stamps.get("FIRST_CONTENT_CHUNK"),
                     stamps.get("NATIVE_TIMING", stamps["REQUEST_END"]))
            for sample, stamps in by_sample.items() if {"REQUEST_START", "REQUEST_END"} <= stamps.keys()}


def draft_snapshots(lines, mode):
    previous = None
    result = []
    for line in lines:
        match = _STATISTICS.search(line)
        if not match or match[1] != mode:
            continue
        values = [float(value) for value in match.groups()[1:]]
        before = previous if previous is not None else [0] * len(values)
        delta = [round(value - old, 6) for value, old in zip(values, before, strict=True)]
        result.append({"delta": dict(zip(_STAT_FIELDS, delta, strict=True)), "raw": line.rstrip()}
                      if all(value >= 0 for value in delta) else None)
        previous = values
    return result


def native_requests(directory: Path, windows):
    outputs = [json.loads(line) for line in (directory / "outputs.jsonl").read_text().splitlines()]
    log = directory / "traces/native/llama-server.log"
    path = directory / "manifest.json"
    manifest = json.loads((path if path.is_file() else directory / "run_intent.json").read_text())
    mode = manifest["spec"]["parameters"].get("decoding", "standard")
    snapshots = draft_snapshots(log.read_text().splitlines(), mode.replace("_", "-")) if log.is_file() else []
    # Cumulative records include warmups. Without all records, attribution is ambiguous.
    if len(snapshots) != len(outputs) + manifest["spec"]["warmups"]:
        snapshots = [None] * len(outputs)
    else:
        snapshots = snapshots[manifest["spec"]["warmups"]:]
    rows = {}
    for output, stats in zip(outputs, snapshots, strict=True):
        sample = output["sample_id"]
        if sample not in windows:
            continue
        native = output["native"]
        rows[sample] = {
            "clock": "monotonic", "request_window_ns": list(windows[sample]),
            "http_timings": native.get("timings"), "server_counters": native.get("server_counters"),
            "draft_side_log": stats,
            "unlocated": ["target_verification", "checkpoint_restore"] if mode != "standard" else [],
        }
    return rows


def window_summary(intervals, start, end):
    spans = sorted((max(start, begin), min(end, stop)) for begin, stop in intervals
                   if begin < end and stop > start and begin <= stop)
    if not spans:
        return None
    total = sum(stop - begin for begin, stop in spans)
    merged = 0
    last = start
    for begin, stop in spans:
        merged += max(0, stop - max(begin, last))
        last = max(last, stop)
    return {"count": len(spans), "duration_sum_ms": total / 1e6, "union_ms": merged / 1e6}
