"""Offline dispatch accounting for the existing ROCprofiler CSV projection."""

import csv
from statistics import median

from edgellm.analysis.speculative_trace import window_summary


FAMILY_VERSION = 1


def kernel_family(name, *, qualified=False):
    name = name.lower()
    for family, markers in (
        ("Fused or composite", ("fused", "fusion")),
        ("Attention", ("flash_att", "attention")),
        ("Q/K/V projection", ("qkv_proj", "q_proj", "k_proj", "v_proj")),
        ("Output projection", ("o_proj", "out_proj")),
        ("Matrix multiply", ("gemm", "gemv", "mul_mat")),
        ("Copy", ("copy", "cpy", "memset")),
        ("Normalization", ("norm",)),
        ("Activation", ("silu", "gelu", "relu")),
        ("Sampling", ("sample",) if qualified else ("sample", "softmax")),
    ):
        if any(marker in name for marker in markers):
            return family
    return "Other or fused"


def trace_rows(path, rejected=None):
    """Yield valid spans with original row numbers and the intact CSV record."""
    with path.open(encoding="utf-8", newline="") as stream:
        for line, row in enumerate(csv.DictReader(stream), 2):
            try:
                start, end = int(row["Start_Timestamp"]), int(row["End_Timestamp"])
                if not 0 <= start <= end:
                    raise ValueError("Invalid timestamp span")
            except (KeyError, ValueError, TypeError):
                if rejected is not None:
                    rejected.append(line)
                continue
            name = row.get("Kernel_Name") or row.get("Function") or row.get("Direction") or row.get("Kind")
            yield start, end, name, line, row


def dispatch_breakdown(families, *, request_bounds=None, output_tokens=None):
    """Use full capture scope unless the caller supplies verified request bounds."""
    if request_bounds is not None and not 0 <= request_bounds[0] < request_bounds[1]:
        raise ValueError("Expected an increasing request interval")
    rows = {}
    observed_durations = []
    for family, spans in sorted(families.items()):
        if request_bounds is not None:
            start, end = request_bounds
            spans = [(max(a, start), min(b, end)) for a, b in spans if a < end and b > start]
        if not spans:
            continue
        durations = [b - a for a, b in spans]
        observed_durations.extend(durations)
        total = sum(durations)
        rows[family] = {
            "count": len(durations), "duration_sum_ns": total,
            "median_duration_ns": median(durations), "max_duration_ns": max(durations),
            "duration_us": duration_quantiles_us(durations),
            "ms_per_output_token": total / 1e6 / output_tokens
            if request_bounds is not None and type(output_tokens) is int and output_tokens > 0 else None,
        }
    totals = sum(row["duration_sum_ns"] for row in rows.values())
    for row in rows.values():
        row["duration_share"] = row["duration_sum_ns"] / totals if totals else None
    spans = [span for entries in families.values() for span in entries]
    bounds = request_bounds or ((min(a for a, _ in spans) - 1, max(b for _, b in spans) + 1) if spans else None)
    union = window_summary(spans, *bounds) if spans and bounds else None
    return {
        "classification_version": FAMILY_VERSION, "scope": "request" if request_bounds else "capture",
        "dispatch_count": sum(row["count"] for row in rows.values()), "duration_sum_ns": totals,
        "active_union_ms": union["union_ms"] if union else None,
        "duration_us": duration_quantiles_us(observed_durations),
        "families": rows,
    }


def duration_quantiles_us(durations_ns):
    ordered = sorted(durations_ns)
    if not ordered:
        return {}
    values = {}
    for percentile in (10, 50, 90, 99):
        index, remainder = divmod((len(ordered) - 1) * percentile, 100)
        right = ordered[min(index + 1, len(ordered) - 1)]
        values[f"p{percentile}"] = (ordered[index] + (right - ordered[index]) * remainder / 100) / 1000
    return values


def capture_dispatch_evidence(path):
    """Derive per-device capture statistics without assuming request clock alignment."""
    devices = {}
    rejected = []
    for start, end, name, _, row in trace_rows(path, rejected):
        device = row.get("Agent_Id") or "unknown"
        devices.setdefault(device, {}).setdefault(kernel_family(name or "", qualified=True), []).append((start, end))
    for device, families in sorted(devices.items()):
        report = dispatch_breakdown(families)
        all_spans = [span for spans in families.values() for span in spans]
        yield {
            "device": device, "scope": "capture-local", "count": report["dispatch_count"],
            "sum_ms": round(report["duration_sum_ns"] / 1e6, 6), "active_union_ms": report["active_union_ms"],
            "duration_quantile_method": "linear (n-1)p", "duration_us": report["duration_us"],
            "rejected_rows_in_file": len(rejected), "phase_unknown_events": len(all_spans),
            "phase_status": "unavailable", "active_ratio": None, "uncovered_ms": None,
            "decode_dispatches_per_token": None,
            "families": {name: {"count": len(spans), "sum_ms": report["families"][name]["duration_sum_ns"] / 1e6,
                                "duration_us": report["families"][name]["duration_us"]}
                         for name, spans in sorted(families.items())},
        }
