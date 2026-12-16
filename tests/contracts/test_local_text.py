from pathlib import Path

import pytest

from edgellm.core.schema import ExperimentSpec
from edgellm.experiment import Experiment


@pytest.mark.parametrize("name,backend", [("mnn", "cpu"), ("transformers", "rocm")])
def test_runtime_smoke_plan(name, backend):
    path = Path(__file__).resolve().parents[2] / "configs/experiments" / f"runtime_{name}_smoke.yaml"
    experiment = Experiment(ExperimentSpec.from_file(path), path.parent)
    candidate, = experiment.plan()
    assert candidate["supported"]
    params = candidate["proposal"]["parameters"]
    adapter = experiment.runtimes[name]
    assert params["backend"] == backend
    assert adapter.rejection(dict(params, backend="cuda"))
    assert adapter.rejection(dict(params, decoding="draft_simple"))
    assert adapter.rejection(dict(params, gpu_layers=1))
    adapter.params = params
    with pytest.raises(ValueError):
        adapter.check_length(32768)
    assert experiment.spec.profiles["benchmark"].collectors == ("native",)


def test_sparse_runtime_pool_preserves_original_candidates():
    root = Path(__file__).resolve().parents[2] / "configs/experiments"
    spec = ExperimentSpec.from_file(root / "feedback_runtime12.yaml")
    old = ExperimentSpec.from_file(root / "feedback_12d_formal_105_extended.yaml")
    previous = {c.candidate_id for c in Experiment(old, root).planner.space() if c.supported}
    experiment = Experiment(spec, root)
    space, seeds = experiment._planned_space()
    pool = {c.candidate_id for c in space if c.supported}
    assert len(previous) == 1728 and previous < pool and len(pool - previous) == 16
    assert len(space) == 108 * 27 + 16
    assert len({c.candidate_id for c in seeds}) == 9
    assert all(c.candidate_id in pool for c in seeds)
    assert spec.goal == old.goal
    assert spec.fixed == old.fixed and spec.matrix == old.matrix
    assert len(spec.search_axes["runtime"]) == 4
    assert len(spec.dataset.settings["sample_ids"]) == 12
    assert len(spec.workloads["held_out"].settings["sample_ids"]) == 12
    assert not set(spec.dataset.settings["sample_ids"]) & set(spec.workloads["held_out"].settings["sample_ids"])
    assert experiment._create("search", spec.search).batch_size == 9


def test_stream_timing_uses_request_boundaries():
    from types import SimpleNamespace as NS
    from edgellm.analysis.metrics import StreamPerformance

    events = [NS(clock="monotonic", sample_id="a", event=e, timestamp_ns=t) for e, t in (
        ("REQUEST_START", 0), ("FIRST_CONTENT_CHUNK", 10000000), ("REQUEST_END", 50000000))]
    output = NS(sample_id="a", native={"source": "mlx_lm", "usage": {"completion_tokens": 3}})
    evidence = NS(manifest=NS(run_id="r"), events=events, outputs=[output])
    metrics = {m.metric: m.value for m in StreamPerformance().analyze(evidence)}
    assert metrics == {"ttft_ms": 10, "tpot_ms": 20, "decode_tps": 50}
    events.pop(1)
    with pytest.raises(ValueError):
        list(StreamPerformance().analyze(evidence))


def test_combined_dashboard_matches_planner():
    from edgellm.core.planner import fingerprint
    from edgellm.dashboard.export import _matrix

    root = Path(__file__).resolve().parents[2] / "configs/experiments"
    spec = ExperimentSpec.from_file(root / "feedback_runtime12.yaml")
    pool = sorted(c.candidate_id for c in Experiment(spec, root).planner.space() if c.supported)
    view = _matrix(spec, root, {"legal_pool_size": len(pool), "legal_pool_sha256": fingerprint(pool)}, {})
    assert view["mask_verified"] and view["legal_count"] == 1744
    assert len(view["extra_rows"]) == 16


def test_round0_runtime_minimum():
    from edgellm.explorer.heuristic import HeuristicSearchPolicy
    from edgellm.explorer.map_elites import MapElitesSettings

    root = Path(__file__).resolve().parents[2] / "configs/experiments"
    spec = ExperimentSpec.from_file(root / "feedback_runtime12.yaml")
    app = Experiment(spec, root)
    pool, seeds = app._planned_space()
    settings = MapElitesSettings.model_validate(spec.search.settings)
    assert settings.round0_min_runtimes == 4
    assert {c.proposal.parameters["runtime"] for c in seeds} == set(spec.runtimes)
    policy = HeuristicSearchPolicy(settings, root)
    assert policy.seeds(reversed(pool), spec.search_axes) == seeds
    for seed in range(10):
        policy = HeuristicSearchPolicy(settings.model_copy(update={"seed": seed}), root)
        selected = policy.seeds(pool, spec.search_axes)
        assert len({c.candidate_id for c in selected}) == 9
        assert len({c.proposal.parameters["runtime"] for c in selected}) == 4
    with pytest.raises(ValueError, match="distinct supported runtimes"):
        policy.seeds([c for c in pool if c.proposal.parameters["runtime"] != "mlx_lm"], spec.search_axes)
