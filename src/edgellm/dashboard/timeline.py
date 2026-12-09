import re
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median

from edgellm.analysis.dispatch import dispatch_breakdown, kernel_family, trace_rows
from edgellm.analysis.resources import energy_evidence, process_evidence
from edgellm.analysis.speculative_trace import request_windows, window_summary
from edgellm.dashboard.evidence import read_json, read_lines

TRACE_FILES = (("GPU kernels", "*_kernel_trace.csv", "kernel"), ("HIP", "*_hip_api_trace.csv", "hip_api"),
               ("HSA", "*_hsa_api_trace.csv", "hsa_api"), ("Memory copy", "*_memory_copy_trace.csv", "memory_copy"))
EVENT_LIMIT = 1600


def _capture_key(path):
    return path.with_name(path.name.split("_", 1)[0])


def _capture_origins(native):
    origins = {}
    # Prefer the first exported dispatch so a local preview starts at GPU activity.
    for _, pattern, _ in TRACE_FILES:
        for path in native.rglob(pattern):
            with closing(trace_rows(path)) as rows:
                first = next(rows, None)
                if first:
                    key = _capture_key(path)
                    origins.setdefault(key, first[0])
    return origins


def _kernel_summary(intervals, start, end):
    summary = window_summary(intervals, start, end)
    complete = sorted((a, b) for a, b in intervals if start <= a and b <= end)
    durations = sorted(b - a for a, b in complete)
    gaps = [b[0] - a[0] for a, b in zip(complete, complete[1:])]
    summary["complete_events"] = len(complete)
    summary["median_duration_us"] = median(durations) / 1e3 if durations else None
    summary["p95_duration_us"] = durations[(95 * len(durations) + 99) // 100 - 1] / 1e3 if durations else None
    summary["median_start_gap_us"] = median(gaps) / 1e3 if gaps else None
    return summary


def _union_intervals(intervals, start, end):
    merged = []
    for lower, upper in sorted((max(a, start), min(b, end)) for a, b in intervals if a < end and b > start):
        if lower >= upper:
            continue
        if merged and lower <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], upper))
        else:
            merged.append((lower, upper))
    return merged


def _overlap(intervals, samples, start, end):
    gpu = _union_intervals(intervals.get("GPU kernels", []), start, end)
    hip = _union_intervals(intervals.get("HIP", []), start, end)
    overlap_ns = 0
    i = j = 0
    while i < len(gpu) and j < len(hip):
        a, b = gpu[i]
        c, d = hip[j]
        overlap_ns += max(0, min(b, d) - max(a, c))
        if b <= d:
            i += 1
        else:
            j += 1
    starts = [a for a, _ in gpu]
    coincident = 0
    for stamp in samples or ():
        index = bisect_right(starts, stamp) - 1
        coincident += index >= 0 and stamp < gpu[index][1]
    return {
        "hip_gpu_union_overlap_ms": overlap_ns / 1e6 if gpu and hip else None,
        "cpu_samples_on_active_gpu": coincident if gpu and samples is not None else None,
        "cpu_samples": len(samples) if samples is not None else None,
    }


def archived_requests(run, ref, windows=None):
    if windows is None:
        windows = request_windows(read_lines(run / "events.jsonl"))
    requests = []
    for line, output in enumerate(read_lines(run / "outputs.jsonl"), 1):
        raw = output.get("native", {})
        usage = raw.get("usage") or {}
        requests.append({"id": output["sample_id"], "window": windows.get(output["sample_id"]),
                         "input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
                         "timings": raw.get("timings"), "finish": raw.get("finish_reason"),
                         "line": line, "source": ref(run / "outputs.jsonl")})
    return requests


def timeline_window(run, receipt, ref, *, start_ms=0, duration_ms=30, request=None):
    if duration_ms <= 0 or duration_ms > 5000:
        raise ValueError("Timeline window must be between 0 and 5000 ms")
    if start_ms < 0:
        raise ValueError("Timeline start must be nonnegative")
    run = Path(run)
    manifest = read_json(run / "manifest.json")
    if not manifest:
        raise ValueError(f"No archived run at {run}")
    windows = request_windows(read_lines(run / "events.jsonl"))
    request = request or next(iter(windows), None)
    request_window = windows.get(request)
    if request and not request_window:
        raise ValueError(f"Request {request} has no verified timestamps")
    requests = archived_requests(run, ref, windows)
    native = run / "traces/native"
    # Legacy diagnostics recorded numeric window intersections, without a
    # calibration from the profiler's clock to the request clock.
    aligned_sources = (receipt.get("rocprof_windows", {}) if request_window and receipt
                       and receipt.get("rocprof_clock") == "monotonic" else {})
    start_ns, width = round(start_ms * 1e6), round(duration_ms * 1e6)
    end_ns = start_ns + width
    event_lanes = []
    capture_stats = []
    dispatches = []
    families = defaultdict(list)
    aligned_intervals = defaultdict(list)
    local_intervals = defaultdict(lambda: defaultdict(list))
    cpu_stamps = None
    origins = _capture_origins(native)
    for lane, pattern, key in TRACE_FILES:
        aligned = key in aligned_sources
        for path in sorted(native.rglob(pattern)):
            source = ref(path)
            capture = _capture_key(path)
            if capture not in origins:
                continue
            origin = request_window[0] if aligned else origins[capture]
            events, intervals, full = [], [], []
            kernel_groups = defaultdict(list)
            rejected = []
            for a, b, name, line, row in trace_rows(path, rejected):
                full.append((a, b))
                if lane == "GPU kernels":
                    kernel_groups[kernel_family(name or "")].append((a, b))
                x, y = a - origin, b - origin
                if x >= end_ns or y <= start_ns:
                    continue
                intervals.append((x, y))
                family = kernel_family(name or "") if lane == "GPU kernels" else lane
                if lane == "GPU kernels":
                    group = family if aligned else f"{family} ({path.name})"
                    families[group].append((x, y))
                if len(events) < EVENT_LIMIT:
                    events.append({"id": f"{path.name}:{line}", "name": name, "family": family,
                                   "start": x, "end": y, "clock": "monotonic" if aligned else "profiler (unverified)",
                                   "request": request if aligned and request_window[0] <= a <= b <= request_window[2] else None,
                                   "token": None,
                                   "queue": row.get("Queue_Id"), "stream": row.get("Stream_Id"),
                                   "correlation": row.get("Correlation_Id"), "source": source, "line": line})
            if lane == "GPU kernels":
                request_record = next((item for item in requests if item["id"] == request), {})
                bounds = (request_window[0], request_window[2]) if aligned and request_window[2] > request_window[0] else None
                dispatches.append({
                    "source": source, "rejected_rows": len(rejected), "clock": "monotonic" if aligned else "capture-local",
                    "capture": dispatch_breakdown(kernel_groups),
                    "request": dispatch_breakdown(kernel_groups, request_bounds=bounds,
                                                  output_tokens=request_record.get("output_tokens")) if bounds else None,
                })
            if full:
                a, b = min(x for x, _ in full), max(y for _, y in full)
                capture_stats.append({"name": lane, "source": source, "span_ms": (b - a) / 1e6,
                                      "stats": window_summary(full, a - 1, b + 1)})
            if intervals:
                if aligned:
                    aligned_intervals[lane].extend(intervals)
                else:
                    local_intervals[capture][lane].extend(intervals)
                event_lanes.append({"name": lane, "aligned": aligned, "events": sorted(events, key=lambda row: row["start"]),
                                    "capture": ref(capture), "origin_ns": origin,
                                    "truncated": len(intervals) > len(events), "source": source,
                                    "stats": window_summary(intervals, start_ns, end_ns)})
    for path in sorted(native.rglob("perf_samples.txt")):
        metadata = read_json(path.with_name("collector.json"), {})
        if not request_window or metadata.get("sample_clock") != "monotonic":
            continue
        events, count, total = [], 0, 0
        if cpu_stamps is None:
            cpu_stamps = []
        pattern = re.compile(r"(\S+)\s+(\d+/\d+)\s+(\d+)\.(\d{9}):")
        with path.open() as stream:
            for number, line in enumerate(stream, 1):
                match = pattern.search(line)
                if not match or match[1] != "llama-server":
                    continue
                total += 1
                ts = int(match[3]) * 10**9 + int(match[4]) - request_window[0]
                if start_ns <= ts < end_ns:
                    count += 1
                    cpu_stamps.append(ts)
                    if len(events) < EVENT_LIMIT:
                        events.append({"id": f"perf:{number}", "name": "CPU sample", "start": ts, "end": ts,
                                       "request": request if ts <= request_window[2] - request_window[0] else None,
                                       "clock": "monotonic", "thread": match[2],
                                       "token": None, "source": ref(path), "line": number})
        event_lanes.append({"name": "CPU samples", "aligned": True, "events": events, "truncated": count > len(events),
                            "stats": {"count": count}, "source": ref(path)})
        capture_stats.append({"name": "CPU samples", "source": ref(path), "stats": {"count": total}})
    series = defaultdict(list)
    if request_window:
        for line, sample in enumerate(read_lines(run / "telemetry.jsonl"), 1):
            if sample["clock"] != "monotonic":
                continue
            stamp = sample["timestamp_ns"] - request_window[0]
            # Retain end-point samples near either boundary for inspection.
            if -100_000_000 <= stamp <= request_window[2] - request_window[0] + 100_000_000:
                series[sample["name"]].append({"time": stamp, "value": sample["value"], "unit": sample["unit"],
                                                "domain": sample["domain"], "source": ref(run / "telemetry.jsonl"), "line": line})
    return {"schema_version": 1, "run_id": manifest["run_id"], "profile": manifest["spec"]["profile"],
            "request": request, "requests": requests, "window_ms": [start_ms, start_ms + duration_ms],
            "lanes": event_lanes, "series": dict(series), "archived_attribution": receipt or None,
            "capture_stats": capture_stats, "dispatches": dispatches,
            "process": process_evidence(native, ref), "energy": energy_evidence(run, manifest, ref),
            "overlap": _overlap(aligned_intervals, cpu_stamps, start_ns, end_ns),
            "capture_overlaps": [{"capture": ref(capture), "origin_ns": origins[capture],
                                  "hip_gpu_union_overlap_ms": _overlap(spans, None, start_ns, end_ns)["hip_gpu_union_overlap_ms"]}
                                 for capture, spans in local_intervals.items()],
            "rocprof_request_alignment": bool(aligned_sources),
            "families": {family: _kernel_summary(intervals, start_ns, end_ns)
                         for family, intervals in sorted(families.items())},
            "manifest": ref(run / "manifest.json"), "events": ref(run / "events.jsonl")}


def representative_windows(locations, branches, ref):
    result = {}
    for branch, data in branches.items():
        found = set()
        for rid, run in data["runs"].items():
            if run["status"] != "COMPLETED":
                continue
            candidate = data["candidates"][run["candidate"]]
            mode = candidate["parameters"].get("decoding", "standard")
            category = mode if run["profile"] == "deep_profile" else "energy" if run["profile"] == "package_energy" else None
            if category is None:
                continue
            categories = {(category, run["candidate"])} if len(data["candidates"]) <= 3 else {category}
            if run["receipts"].get("cpu_trace", {}).get("availability") == "COLLECTED":
                categories.add("cpu")
            if categories <= found:
                continue
            receipt = next((row for row in candidate["diagnostics"].get("requests", []) if row["run_id"] == rid), None)
            path = locations[branch] / "runs" / rid
            if category != "energy" and not run["receipts"] and not (path / "telemetry.jsonl").is_file():
                continue
            request_bounds = (receipt or {}).get("request_window_ns")
            start = (request_bounds[1] - request_bounds[0]) / 1e6 if (
                "cpu" in categories and request_bounds and request_bounds[1] is not None
            ) else 0
            result[f"{branch}:{rid}"] = timeline_window(path, receipt, ref,
                                                       start_ms=round(start, 3), duration_ms=25)
            found.update(categories)
            if len(data["candidates"]) > 3 and len(found) == 5:
                break
    return result
