from collections import Counter, defaultdict
from pathlib import Path

# Display metadata covers measured values and explicit gaps in the trace matrix.
METRICS = {
    "overall_pass_rate": ("Pass rate", "%", "Eligible development samples", "Archive quality evaluation"),
    "tpot_ms": ("TPOT", "ms/token", "Actual output tokens", "Native timings; clean profile"),
    "decode_tps": ("Decode rate", "tokens/s", "Actual output tokens", "Native timings; clean profile"),
    "ttft_ms": ("Time to first token", "ms", "Request", "Client first content chunk"),
    "prefill_tps": ("Prefill rate", "tokens/s", "Native prompt tokens", "Native prefill rate; clean profile"),
    "package_j_per_100_tokens": ("Package energy", "J/100 tokens", "Actual output tokens", "APU package power integration"),
    "package_energy_j": ("Integrated package energy", "J", "Measured request", "Trapezoidal integration of validated package samples"),
    "package_average_w": ("Mean package power", "W", "Measured request duration", "Integrated package joules divided by request duration"),
    "package_peak_w": ("Sampled peak package power", "W", "Named package domain", "Maximum package sample in the declared window"),
    "peak_memory_bytes": ("Peak memory", "B", "Named memory domain", "Comparable archived process or device peak"),
    "process_rss_high_water": ("Process RSS high-water", "B", "Server process", "Maximum reported VmHWM across archived diagnostic snapshots"),
    "trace_repeats": ("Diagnostic repetitions", "runs", "Candidate", "Archive diagnostic evidence run IDs"),
    "tpot_ms_stdev": ("TPOT repeat spread", "ms/token", "Clean repetitions", "Archive sample standard deviation"),
    "weighted_score": ("Weighted score", "points", "Archive ranking cohort", "Published ranking output"),
    "kernel_duration_ms": ("Kernel duration sum", "ms", "Diagnostic profile", "rocprofv3 kernel intervals; may overlap"),
    "kernel_count": ("GPU dispatch count", "events", "Diagnostic profile", "rocprofv3 kernel trace rows"),
    "kernel_queue_gap_p50_ms": ("Kernel queue gap median", "ms", "Same-queue positive gaps", "rocprofv3 kernel intervals"),
    "hip_api_duration_ms": ("HIP duration sum", "ms", "Diagnostic profile", "rocprofv3 HIP intervals"),
    "hip_api_count": ("HIP call count", "events", "Diagnostic profile", "rocprofv3 HIP API trace rows"),
    "explicit_memory_copy_bytes": ("Explicit copy volume", "B", "Diagnostic profile", "ROCm trace database"),
    "memory_copy_count": ("Explicit memory copy count", "events", "Diagnostic profile", "rocprofv3 memory copy trace rows"),
    "memory_copy_duration_ms": ("Explicit memory copy duration", "ms", "Diagnostic profile", "Sum of rocprofv3 copy intervals"),
    "gpu_activity_peak_pct": ("Peak sampled GPU activity", "%", "Diagnostic profile", "AMD SMI"),
    "perf_cycles": ("CPU cycles", "cycles", "Profiled process", "perf stat"),
    "perf_page_faults": ("CPU page faults", "faults", "Profiled process", "perf stat"),
    "perf_context_switches": ("CPU context switches", "events", "Profiled process", "perf stat"),
    "draft_tokens_generated": ("Draft tokens proposed", "tokens", "Request", "Native speculative decode statistics"),
    "draft_tokens_accepted": ("Draft tokens accepted", "tokens", "Request", "Native speculative decode statistics"),
    "draft_acceptance_rate": ("Draft token acceptance", "ratio", "Actual draft tokens proposed", "Accepted / proposed; undefined with zero proposals"),
    "native_draft_generation_ms": ("Draft generation", "ms", "Request", "HTTP-adjacent cumulative log difference"),
    "hardware_occupancy": ("Physical CU occupancy", "%", "Device dispatch", "Validated hardware counters"),
    "memory_bandwidth": ("Physical memory bandwidth", "GB/s", "Named hardware domain", "Validated hardware counters"),
    "sustained_tpot_ms": ("10-minute sustained TPOT", "ms/token", "Actual output tokens per window", "Requires a separate sustained measurement"),
}


def coverage_ledger(branches):
    ledger = {}
    for policy, branch in branches.items():
        profiles = Counter()
        collectors = defaultdict(list)
        measured = Counter()
        for run in branch["runs"].values():
            profiles[(run["profile"], run["status"], bool(run["simulation"]))] += 1
            for name, receipt in run["receipts"].items():
                collectors[(name, run["profile"], receipt.get("availability") or "UNKNOWN",
                            receipt.get("reason") or receipt.get("sample_export_error"),
                            bool(run["simulation"]))].append({"run": run["id"], "source": receipt["source"]})
        for candidate in branch["candidates"].values():
            keys = {key for key, value in candidate["metrics"].items() if value is not None}
            keys.update(feature["signal"] for feature in candidate["diagnostics"].get("features", [])
                        if feature.get("median") is not None)
            measured.update(keys)
        ledger[policy] = {
            "profiles": [{"profile": profile, "status": status, "simulated": simulated, "runs": count}
                         for (profile, status, simulated), count in sorted(profiles.items())],
            "collectors": [{"collector": name, "profile": profile, "availability": state,
                            "reason": reason, "simulated": simulated, "receipts": receipts}
                           for (name, profile, state, reason, simulated), receipts in collectors.items()],
            "measured_candidate_counts": dict(sorted(measured.items())),
        }
    return ledger


def read_json(path, default=None):
    if not path.is_file():
        return default
    import json
    return json.loads(path.read_text(encoding="utf-8"))


def read_lines(path):
    import json
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)


def artifact(run: Path, relative: str) -> Path | None:
    path = (run / relative).resolve()
    return path if path.is_relative_to(run.resolve()) and path.is_file() else None
