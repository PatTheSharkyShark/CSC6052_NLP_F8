"""Correlate AMD SMI samples with llama-server process IDs and request windows."""

import argparse
import json
import re
from pathlib import Path


def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def _layers(run: Path) -> list[tuple[int, int]]:
    log = (run / "traces/native/llama-server.log").read_text(encoding="utf-8")
    return [(int(done), int(total)) for done, total in re.findall(r"offloaded (\d+)/(\d+) layers to GPU", log)]


def _check_layers(run: Path, backend: str) -> bool:
    layers = _layers(run)
    if backend == "rocm":
        return bool(layers) and all(done == total and total > 0 for done, total in layers)
    return bool(layers) and all(done == 0 for done, _ in layers)


def _inspect(run: Path, manifest: dict) -> dict:
    runtime = manifest["runtime"]
    parameters = manifest["spec"]["parameters"]
    layers = _layers(run)
    events = _rows(run / "events.jsonl")
    starts = [event["timestamp_ns"] for event in events if event["event"] == "REQUEST_START"]
    ends = [event["timestamp_ns"] for event in events if event["event"] == "REQUEST_END"]
    windows = tuple(zip(starts, ends, strict=True))
    trace = run / "traces/native/gpu_verification/samples.jsonl"
    samples = [
        sample for sample in _rows(trace)
        if any(sample["timestamp_ns"] <= end and sample["finished_ns"] >= start for start, end in windows)
    ]
    activities, occupancies, process_gfx = [], [], []
    matched = 0
    for sample in samples:
        for gpu in sample["usage"]["gpu_data"]:
            value = gpu.get("usage", {}).get("gfx_activity", {}).get("value")
            if isinstance(value, (int, float)):
                activities.append(value)
        for gpu in sample["processes"]:
            for row in gpu.get("process_list", []):
                process = row.get("process_info", {})
                if not isinstance(process, dict) or process.get("pid") != runtime["pid"]:
                    continue
                matched += 1
                occupancy = process.get("cu_occupancy")
                if isinstance(occupancy, (int, float)):
                    occupancies.append(occupancy)
                gfx_time = process.get("usage", {}).get("gfx", {}).get("value")
                if isinstance(gfx_time, (int, float)):
                    process_gfx.append(gfx_time)
    peak_activity = max(activities, default=0)
    peak_cu = max(occupancies, default=0)
    active_process = peak_cu > 0 or max(process_gfx, default=0) > 0
    if parameters["backend"] == "rocm":
        verified = bool(
            runtime["device"].startswith("ROCm") and _check_layers(run, "rocm") and
            matched and active_process and peak_activity > 0
        )
    else:
        verified = runtime["device"] == "cpu" and bool(samples) and _check_layers(run, "cpu") and not active_process
    return {
        "run_id": manifest["run_id"], "backend": parameters["backend"], "quantization": parameters["quantization"],
        "pid": runtime["pid"], "device": runtime["device"], "offloaded_layers": layers[-1] if layers else None,
        "request_overlapping_samples": len(samples), "matching_gpu_process_samples": matched,
        "peak_gpu_activity_percent": peak_activity, "peak_process_cu_occupancy": peak_cu,
        "verified": verified, "raw_trace": str(trace.relative_to(run.parent.parent)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", type=Path)
    args = parser.parse_args()
    evidence, benchmark = {}, {}
    for path in sorted((args.experiment / "runs").glob("*/manifest.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        spec = manifest["spec"]
        if manifest["status"] != "COMPLETED":
            continue
        if spec["contributes_to_comparison"]:
            backend = spec["parameters"]["backend"]
            record = benchmark.setdefault(spec["candidate_id"], {})
            record[spec["repeat"]] = _check_layers(path.parent, backend)
            continue
        if spec["profile"] != "device_verification":
            continue
        item = _inspect(path.parent, manifest)
        item["candidate_id"] = spec["candidate_id"]
        evidence[(item["backend"], item["quantization"])] = item
    for item in evidence.values():
        runs = benchmark.get(item["candidate_id"], {})
        item["benchmark_runs"] = len(runs)
        item["benchmark_layer_offload_verified"] = bool(runs) and all(runs.values())
        item["verified"] = item["verified"] and item["benchmark_layer_offload_verified"]
    expected = {(backend, quant) for backend in ("cpu", "rocm") for quant in ("Q4_K_M", "Q8_0")}
    verified = expected == evidence.keys() and all(item["verified"] for item in evidence.values())
    print(json.dumps({"verified": verified, "runs": [evidence[key] for key in sorted(evidence)]}, indent=2))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
