"""Diagnostic-only process evidence, with no cross-domain memory totals."""

import csv
import json
import math
from collections import defaultdict
from functools import lru_cache

from edgellm.analysis.dispatch import capture_dispatch_evidence, dispatch_breakdown, kernel_family, trace_rows
from edgellm.analysis.energy import package_energy_observations
from edgellm.analysis.metrics import RunEvidence
from edgellm.core.schema import InferenceOutput, RunManifest, RuntimeEvent, TelemetrySample


def _json_lines(path):
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            yield from (json.loads(line) for line in stream if line.strip())


def perf_counters(path):
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.reader(stream):
            yield from _perf_counter(row)


def _perf_counter(row):
    if len(row) < 5 or not row[2] or row[0].startswith("#"):
        return
    value = runtime = running_pct = None
    try:
        value, runtime, running_pct = float(row[0]), int(row[3]), float(row[4])
    except ValueError:
        pass
    valid = (value is not None and math.isfinite(value) and value >= 0
             and runtime is not None and runtime > 0 and running_pct == 100)
    yield {"counter": row[2], "value": value if valid else None, "unit": row[1] or "count",
           "running_ns": runtime, "running_pct": running_pct,
           "reason": None if valid else "Counter unavailable, invalid or multiplexed"}


def perf_interval_summary(path):
    """Use matched interior perf intervals; never assume alignment with request phases."""
    bins = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.reader(stream):
            try:
                end = float(row[0])
            except (IndexError, ValueError):
                continue
            if math.isfinite(end) and end > 0:
                for event in _perf_counter(row[1:]):
                    bins[end][event["counter"]] = event
    times = sorted(bins)
    matched, service = [], []
    for start, end in zip(times, times[1:-1]):
        rows = bins[end]
        ins, cyc, clock = (rows.get(name, {}) for name in ("instructions", "cycles", "task-clock"))
        if (ins.get("value") is not None and cyc.get("value") and ins["running_ns"] == cyc["running_ns"]
                and ins["running_pct"] == cyc["running_pct"]):
            matched.append((ins["value"], cyc["value"], (end-start)*1000, ins["running_pct"]))
        if clock.get("value") is not None and clock["unit"] == "msec":
            service.append((clock["value"], (end-start)*1000))
    instructions = sum(row[0] for row in matched)
    cycles = sum(row[1] for row in matched)
    clock_ms = sum(row[0] for row in service)
    wall_ms = sum(row[1] for row in service)
    return {
        "scope": "attached_server_process_interior_perf_intervals", "phase_status": "unavailable",
        "available_intervals": max(0, len(times)-2), "matched_pmu_intervals": len(matched),
        "task_clock_intervals": len(service), "instructions": instructions if matched else None,
        "cycles": cycles if matched else None, "ipc": instructions / cycles if cycles else None,
        "minimum_running_pct": min((row[3] for row in matched), default=None),
        "pmu_wall_ms": sum(row[2] for row in matched) if matched else None,
        "task_clock_ms": clock_ms if service else None, "task_clock_wall_ms": wall_ms if service else None,
        "delivered_core_equivalents": clock_ms / wall_ms if wall_ms else None,
        "unavailable": sorted({name for rows in bins.values() for name in rows
                               if not any(row.get(name, {}).get("value") is not None for row in bins.values())}),
    }


def process_evidence(native, ref):
    result = {"perf": [], "memory": []}
    for path in sorted(native.rglob("perf_stat.csv")):
        receipt = json.loads(path.with_name("collector.json").read_text()) if path.with_name("collector.json").is_file() else {}
        codes = receipt.get("perf_exit_codes")
        intervals = perf_interval_summary(path) if receipt.get("perf_interval_ms") else None
        counters = [] if intervals is not None else list(perf_counters(path))
        if codes and codes[0] not in (0, -2, 130):
            intervals = None
            for row in counters:
                row.update(value=None, reason=f"perf stat exited with {codes[0]}")
        result["perf"].append({"source": ref(path), "receipt": ref(path.with_name("collector.json")),
                               "pid": receipt.get("pid"), "scope": receipt.get("counter_scope", "legacy collector scope"),
                               "exit_codes": codes, "counters": counters})
        if intervals is not None:
            result["perf"][-1]["interval_summary"] = intervals
            result["perf"][-1]["tids_at_attach"] = receipt.get("perf_tids")
            result["perf"][-1]["inheritance"] = receipt.get("perf_inheritance")
    for path in sorted(native.rglob("process_memory.jsonl")):
        for observed in _json_lines(path):
            result["memory"].append({**observed, "source": ref(path)})
    return result


def process_memory_summary(observations):
    """Report maxima within distinct archived process-memory domains."""
    keys = ("process_rss_high_water", "process_rss", "process_pss")
    rows = [row for row in observations if row.get("scope") == "post_request_process_snapshot"]
    return {key: max((row["metrics"][key]["bytes"] for row in rows if key in row["metrics"]), default=None)
            for key in keys}


def energy_evidence(run, manifest, ref):
    if manifest["spec"]["profile"] != "package_energy":
        return []
    evidence = RunEvidence(
        RunManifest.model_validate(manifest),
        tuple(InferenceOutput.model_validate(row) for row in _json_lines(run / "outputs.jsonl")),
        tuple(RuntimeEvent.model_validate(row) for row in _json_lines(run / "events.jsonl")),
        tuple(TelemetrySample.model_validate(row) for row in _json_lines(run / "telemetry.jsonl")),
        run,
    )
    return [{**row.model_dump(mode="json"), "artifact": ref(run / "telemetry.jsonl"),
             "receipt": ref(run / "traces/native/package_power/collector.json")}
            for row in package_energy_observations(evidence)]


def feedback_resources(root, trial, *, detailed=False):
    """Project one completed diagnostic per candidate into bounded Advisor evidence."""
    runs = trial.diagnostics.get("evidence_run_ids", ())
    for run_id in sorted(runs, key=lambda key: (root / key / "rocprof_summary.json").is_file()):
        result = _feedback_capture(root / run_id, trial.candidate_id, detailed)
        if result:
            return result
    return None

@lru_cache(maxsize=512)
def _feedback_capture(run, candidate_id, detailed=False):
    path = run / "manifest.json"
    if not path.is_file():
        return None
    manifest = RunManifest.model_validate_json(path.read_text())
    if (manifest.simulated or manifest.status != "COMPLETED"
            or manifest.spec.profile != "deep_profile" or manifest.spec.candidate_id != candidate_id):
        return None
    native = run / "traces/native"
    registered = set(manifest.artifacts.values())
    result = {"run_id": run.name, "gpu_layers": manifest.runtime.get("offloaded_layers")}
    kernels = []
    for path in sorted(native.rglob("*_kernel_trace.csv")):
        source = str(path.relative_to(run))
        if source not in registered:
            continue
        if detailed:
            kernels.extend({"source": source, **row} for row in capture_dispatch_evidence(path))
            continue
        groups = defaultdict(list)
        rejected = []
        for start, end, name, _, _ in trace_rows(path, rejected):
            groups[kernel_family(name or "")].append((start, end))
        if groups:
            report = dispatch_breakdown(groups)
            kernels.append({"scope": "capture-local", "source": source,
                            "count": report["dispatch_count"], "sum_ms": round(report["duration_sum_ns"] / 1e6, 3),
                            "active_union_ms": report["active_union_ms"], "rejected_rows": len(rejected),
                            "families_ms": {name: round(row["duration_sum_ns"] / 1e6, 3)
                                            for name, row in report["families"].items()}})
    if kernels:
        result["kernel_captures"] = kernels
    evidence = process_evidence(native, lambda path: str(path.relative_to(run)))
    cpu = [row for row in evidence["perf"] if row["source"] in registered
           and row["receipt"] in registered and row["pid"] == manifest.runtime.get("server_pid")
           and row["scope"] == "attached_server_process"]
    memory = [row for row in evidence["memory"] if row["source"] in registered]
    if cpu:
        result["cpu"] = cpu
    if memory:
        result["memory"] = memory
    if detailed:
        native_requests = []
        for row in _json_lines(run / "outputs.jsonl"):
            timings = row.get("native", {}).get("timings", {})
            if timings.get("prompt_n") and timings.get("predicted_n"):
                native_requests.append({
                    "sample_id": row["sample_id"], "scope": "native_request", "source": "outputs.jsonl",
                    "prefill_ms": timings.get("prompt_ms"), "decode_ms": timings.get("predicted_ms"),
                    "prompt_tokens": timings["prompt_n"], "output_tokens": timings["predicted_n"],
                    "draft_tokens": timings.get("draft_n"), "accepted_draft_tokens": timings.get("draft_n_accepted"),
                    "gpu_cpu_phase_alignment": "unavailable",
                })
        result["native_requests"] = native_requests
    return result if kernels or cpu or memory else None
