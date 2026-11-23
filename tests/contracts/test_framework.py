import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from edgellm.analysis.normalize import normalize
from edgellm.analysis.pareto import frontier
from edgellm.analysis.recommend import recommend
from edgellm.core.registry import Registry
from edgellm.core.schema import (
    CandidateProposal, ExperimentSpec, InferenceOutput, MetricConstraint, NormalizedObservation,
    Objective, PluginSpec, Record, ResearchGoal, TaskSample, TrialSummary,
)
from edgellm.evaluation.tinymmlu import TinyMMLUEvaluator
from edgellm.experiment import Experiment
from edgellm.runtimes.llamacpp import LlamaCppRuntime, LlamaLaunchSettings, verify_layer_offload

ROOT = Path(__file__).resolve().parents[2]


def test_stream_times_out_even_when_server_keeps_sending_events(tmp_path):
    path = tmp_path / "server.sock"
    sample = TaskSample(
        sample_id="heartbeat", source={}, input={"messages": [{"role": "user", "content": "hello"}]}, reference={},
    )
    runtime = LlamaCppRuntime(LlamaLaunchSettings(
        binary=Path("/unused"), revision="1" * 40, backend="cpu", context_capacity_tokens=512,
        max_output_tokens=16, seed=42, timeout_s=0.15,
    ))
    runtime._socket_path = path
    stopped = threading.Event()
    emitted = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        server.listen()

        def serve():
            connection, _ = server.accept()
            with connection:
                connection.recv(4096)
                connection.sendall(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n")
                event = b'data: {"choices":[{"delta":{"content":"x"}}]}\n'
                framed = f"{len(event):x}\r\n".encode() + event + b"\r\n"
                while not stopped.is_set():
                    try:
                        connection.sendall(framed)
                    except OSError:
                        break
                    stopped.wait(0.01)

        worker = threading.Thread(target=serve)
        worker.start()
        start = time.monotonic()
        try:
            with pytest.raises(TimeoutError, match="Generation exceeded .*heartbeat"):
                runtime.stream(sample, lambda event, *_: emitted.append(event))
            assert emitted == ["FIRST_CONTENT_CHUNK"]
            assert time.monotonic() - start < 1
        finally:
            stopped.set()
            worker.join(timeout=1)


def test_discover_plugin_with_own_configuration(monkeypatch):
    class Settings(Record):
        suffix: str

    def register(registry):
        registry.register("search", "example", Settings, lambda settings, base: base / settings.suffix)

    extension = SimpleNamespace(name="example", load=lambda: register)
    monkeypatch.setattr("edgellm.core.registry.entry_points", lambda group: [extension])
    registry = Registry()
    registry.discover()
    spec = PluginSpec(name="example", settings={"suffix": "registered"})
    assert registry.create("search", spec, ROOT) == ROOT / "registered"
    with pytest.raises(ValidationError):
        registry.create("search", PluginSpec(name="example"), ROOT)
    with pytest.raises(ValueError, match="already registered"):
        registry.discover()


def test_n_dimensional_plan_exclusions_and_measurement_slots():
    config = ROOT / "configs/experiments/mock_2x2.yaml"
    spec = ExperimentSpec.from_file(config)
    spec = spec.model_copy(update={
        "matrix": {**spec.matrix, "context": (512, 1024, 2048), "decoding": ("standard", "other")},
        "exclude": ({"backend": "cpu", "decoding": "other"},),
    })
    planner = Experiment(spec, config.parent).planner
    candidates = planner.space()
    assert len(candidates) == 24
    assert len({item.candidate_id for item in candidates}) == len(candidates)
    assert sum(not item.supported for item in candidates) == 6
    valid = next(item for item in candidates if item.supported)
    assert [(run.profile, run.repeat) for run in planner.runs(valid)] == [
        ("benchmark", 0), ("benchmark", 1), ("deep_profile", 0),
    ]
    invalid = next(item for item in candidates if not item.supported)
    with pytest.raises(ValueError, match="unsupported"):
        planner.accept(invalid.proposal, {item.candidate_id: item for item in candidates})
    with pytest.raises(ValueError, match="unsupported"):
        planner.accept(CandidateProposal(proposal_id="p-unknown", parameters={"runtime": "unregistered"}), {})


def test_real_config_declares_four_candidates_and_independent_verification():
    config = ROOT / "configs/experiments/mvp_2x2.yaml"
    planner = Experiment(ExperimentSpec.from_file(config), config.parent).planner
    candidates = planner.space()
    assert {
        (item.proposal.parameters["backend"], item.proposal.parameters["quantization"])
        for item in candidates if item.supported
    } == {(backend, quant) for backend in ("cpu", "rocm") for quant in ("Q4_K_M", "Q8_0")}
    for item in candidates:
        runs = tuple(planner.runs(item))
        benchmark = [run for run in runs if run.contributes_to_comparison]
        assert len(benchmark) == 5
        assert all(run.collectors == ("native",) and run.warmups == 2 for run in benchmark)
        verification, = [run for run in runs if not run.contributes_to_comparison]
        assert verification.collectors == ("gpu_verification",)


def observation(**changes):
    fields = {
        "run_id": "r-test", "metric": "ttft_ms", "value": 0.5, "unit": "s",
        "scope": "request", "domain": "inference", "method": "chunk", "source": "test",
    }
    return NormalizedObservation(**(fields | changes))


def test_normalize_preserves_availability_and_provenance():
    converted = normalize(observation())
    assert converted.value == 500 and converted.unit == "ms"
    assert converted.method == "chunk" and converted.source == "test"
    missing = normalize(observation(value=None, reason="unavailable"))
    assert missing.value is None and missing.reason == "unavailable"
    with pytest.raises(ValidationError):
        observation(value=None)


def trial(name, *, rate, latency, method="chunk", simulated=False):
    return TrialSummary(
        candidate_id=f"c-{name}", parameters={}, status="COMPLETED", run_ids=(f"r-{name}",),
        partition="partition", simulated=simulated,
        metrics={"decode_tps": rate, "ttft_ms": latency},
        metric_signatures={
            "decode_tps": ("token/s", "request", "inference", "native"),
            "ttft_ms": ("ms", "request", "inference", method),
        },
    )


def test_recommendation_requires_comparable_measured_feasible_candidates():
    goal = ResearchGoal(
        objectives=(Objective(metric="decode_tps", direction="max"), Objective(metric="ttft_ms", direction="min")),
        constraints=(MetricConstraint(metric="ttft_ms", operator="<=", value=25),),
    )
    fast = trial("fast", rate=30, latency=20)
    slow = trial("slow", rate=10, latency=40)
    simulated = trial("mock", rate=999, latency=1, simulated=True)
    assert frontier((slow, fast), goal.objectives) == ("c-fast",)
    selected = recommend((slow, simulated, fast), goal, simulated=False)
    assert selected.status == "SELECTED" and selected.evidence_run_ids == ("r-fast",)
    incompatible = trial("other", rate=90, latency=10, method="native_token")
    for trials in ((fast, incompatible), (slow,), (simulated,)):
        assert recommend(trials, goal, simulated=False).status == "NO_FEASIBLE_MEASURED_CANDIDATE"


def test_runtime_rejects_gpu_fallback_and_wrong_device():
    assert verify_layer_offload("using device ROCm0\noffloaded 25/25 layers to GPU", "ROCm0") == (25, 25)
    assert verify_layer_offload("offloaded 0/25 layers to GPU", "cpu") == (0, 25)
    with pytest.raises(RuntimeError, match="full"):
        verify_layer_offload("using device ROCm0\noffloaded 0/25 layers to GPU", "ROCm0")
    with pytest.raises(RuntimeError, match="placement"):
        verify_layer_offload("using device ROCm1\noffloaded 25/25 layers to GPU", "ROCm0")
    with pytest.raises(RuntimeError, match="unexpectedly"):
        verify_layer_offload("offloaded 25/25 layers to GPU", "cpu")


def test_choice_evaluation_requires_a_choice():
    sample = TaskSample(sample_id="test", source={}, input={}, reference={"choice": "A"})
    evaluator = TinyMMLUEvaluator()
    assert evaluator.score(sample, InferenceOutput(sample_id="test", text="Answer: A.")).value == 1
    assert evaluator.score(sample, InferenceOutput(sample_id="test", text="A plausible option is B.")).value == 0
