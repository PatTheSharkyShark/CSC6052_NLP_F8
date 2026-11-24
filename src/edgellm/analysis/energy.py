import json
from bisect import bisect_left, bisect_right

from edgellm.analysis.recommend import PACKAGE_ENERGY
from edgellm.core.schema import NormalizedObservation


def integrate_power(samples, start, end, max_gap_ns):
    timestamps = [ts for ts, _ in samples]
    left = bisect_right(timestamps, start) - 1
    right = bisect_left(timestamps, end)
    if end <= start or left < 0 or right >= len(samples) or right - left < 2:
        return None
    joules, peak = 0.0, None
    for (first, p1), (last, p2) in zip(samples[left:right], samples[left + 1:right + 1]):
        span = last - first
        if not 0 < span <= max_gap_ns:
            return None
        lower, upper = max(start, first), min(end, last)
        p_lower = p1 + (p2 - p1) * (lower - first) / span
        p_upper = p1 + (p2 - p1) * (upper - first) / span
        joules += (upper - lower) * (p_lower + p_upper) / 2_000_000_000
        peak = max(p_lower, p_upper, peak or 0)
    return joules, peak


def package_energy_observations(evidence):
    collector = evidence.raw_dir / "traces/native/package_power/collector.json"
    if not collector.is_file():
        return
    metadata = json.loads(collector.read_text())
    events = {(event.sample_id, event.event): event.timestamp_ns
              for event in evidence.events if event.clock == "monotonic"
              and event.event in {"REQUEST_START", "REQUEST_END"}}
    samples = sorted((sample.timestamp_ns, sample.value) for sample in evidence.telemetry
                     if sample.name == "package_power" and sample.unit == "W"
                     and sample.clock == "monotonic" and sample.source == "amdgpu_hwmon"
                     and sample.domain == "apu_package")
    for output in evidence.outputs:
        start = events.get((output.sample_id, "REQUEST_START"), 0)
        end = events.get((output.sample_id, "REQUEST_END"), 0)
        reason = metadata.get("reason", "Insufficient power samples across request")
        tokens = (output.native.get("usage") or {}).get("completion_tokens")
        energy = None
        if metadata["availability"] == "COLLECTED":
            energy = integrate_power(samples, start, end, int(4e9 * metadata["interval_s"]))
        joules, peak = energy if energy else (None, None)
        per_100 = 100 * joules / tokens if joules is not None and type(tokens) is int and tokens > 0 else None
        if energy and per_100 is None:
            reason = "Output token count unavailable"
        average = joules * 1e9 / (end - start) if joules is not None else None
        for metric, value, unit in (
            ("package_energy_j", joules, "J"), ("package_average_w", average, "W"),
            ("package_peak_w", peak, "W"), (PACKAGE_ENERGY, per_100, "J/100 tokens"),
        ):
            yield NormalizedObservation(
                run_id=evidence.manifest.run_id, sample_id=output.sample_id, metric=metric, value=value,
                unit=unit, scope="request", domain="apu_package", source="amdgpu_hwmon",
                method=f"request_power_trapezoid:{metadata.get('apu_pci_address')}:{metadata.get('interval_s')}",
                reason=reason if value is None else None,
            )
