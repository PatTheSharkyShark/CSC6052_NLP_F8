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
