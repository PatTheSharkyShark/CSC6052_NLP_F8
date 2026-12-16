from collections.abc import Iterable
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Protocol

from edgellm.core.schema import InferenceOutput, NormalizedObservation, RunManifest, RuntimeEvent, TelemetrySample


@dataclass(frozen=True)
class RunEvidence:
    manifest: RunManifest
    outputs: tuple[InferenceOutput, ...]
    events: tuple[RuntimeEvent, ...]
    telemetry: tuple[TelemetrySample, ...]
    raw_dir: Path


class AnalyzerPlugin(Protocol):
    def analyze(self, evidence: RunEvidence) -> Iterable[NormalizedObservation]: ...


class NativePerformance:
    def analyze(self, evidence: RunEvidence) -> Iterable[NormalizedObservation]:
        benchmark = evidence.raw_dir / "traces/native/llama-bench.jsonl"
        if benchmark.is_file():
            kinds = {}
            for line in benchmark.read_text().splitlines():
                row = json.loads(line)
                name = "prefill_tps" if row["n_prompt"] > 0 else "decode_tps"
                if name in kinds or len(row["samples_ts"]) != evidence.manifest.spec.warmups + 1:
                    raise ValueError("Unexpected llama-bench scenario or repetition count")
                kinds[name] = row
            if kinds.keys() != {"prefill_tps", "decode_tps"}:
                raise ValueError("llama-bench output is missing its prefill or decode scenario")
            for name, row in kinds.items():
                yield NormalizedObservation(
                    run_id=evidence.manifest.run_id, metric=name, value=row["samples_ts"][-1],
                    unit="token/s", scope="run", domain="inference", method=f"llama_bench_{name}",
                    source="llama_bench",
                )
        for output in evidence.outputs:
            native = output.native
            for metric, field, unit, method in (
                ("decode_tps", "decode_tps", "token/s", "runtime_native_decode"),
                ("ttft_ms", "ttft_ms", "ms", "client_first_content_chunk"),
            ):
                if metric == "decode_tps" and benchmark.is_file():
                    continue
                value = native.get(field)
                yield NormalizedObservation(
                    run_id=evidence.manifest.run_id, sample_id=output.sample_id,
                    metric=metric, value=value, unit=unit, scope="request", domain="inference",
                    method=method, source=str(native.get("source", "runtime")),
                    reason=None if value is not None else "runtime measurement unavailable",
                )
            timings = native.get("timings") or {}
            server_metrics = []
            if timings and not benchmark.is_file():
                server_metrics.append(("prefill_tps", timings.get("prompt_per_second"), "token/s"))
                server_metrics.append(("tpot_ms", timings.get("predicted_per_token_ms"), "ms/token"))
            if evidence.manifest.runtime.get("speculative"):
                drafted, accepted = timings.get("draft_n", 0), timings.get("draft_n_accepted", 0)
                if type(drafted) is not int or type(accepted) is not int or not 0 <= accepted <= drafted:
                    raise ValueError("Invalid speculative token counters")
                server_metrics.extend((
                    ("draft_tokens_generated", drafted, "token"),
                    ("draft_tokens_accepted", accepted, "token"),
                    ("draft_acceptance_rate", accepted / drafted if drafted else None, "ratio"),
                ))
            for metric, value, unit in server_metrics:
                yield NormalizedObservation(
                    run_id=evidence.manifest.run_id, sample_id=output.sample_id, metric=metric, value=value,
                    unit=unit, scope="request", domain="inference", method=f"llama_server_{metric}", source="llama_cpp",
                    reason=None if value is not None else "no tokens drafted" if metric == "draft_acceptance_rate"
                    else "runtime measurement unavailable",
                )


class StreamPerformance:
    """Compare first content and post-first-token delivery on one runner clock."""

    def analyze(self, evidence):
        stamps = {(e.sample_id, e.event): e.timestamp_ns for e in evidence.events if e.clock == "monotonic"}
        for output in evidence.outputs:
            key = output.sample_id
            start = stamps[key, "REQUEST_START"]
            first = stamps.get((key, "FIRST_CONTENT_CHUNK"))
            end = stamps[key, "REQUEST_END"]
            tokens = (output.native.get("usage") or {}).get("completion_tokens")
            if first is None or not start <= first <= end:
                raise ValueError("Missing or invalid first-content event")
            tpot = (end-first)/1e6/(tokens-1) if type(tokens) is int and tokens > 1 and end > first else None
            for metric, value, unit in (
                ("ttft_ms", (first-start)/1e6, "ms"),
                ("tpot_ms", tpot, "ms/token"),
                ("decode_tps", 1000/tpot if tpot else None, "token/s"),
            ):
                yield NormalizedObservation(
                    run_id=evidence.manifest.run_id, sample_id=key, metric=metric, value=value,
                    scope="request", domain="inference", unit=unit, method="client_stream_delivery_v1",
                    source=output.native["source"], reason=None if value is not None else "No decode interval",
                )
