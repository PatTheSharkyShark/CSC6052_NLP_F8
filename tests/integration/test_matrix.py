import json
from collections import Counter
from pathlib import Path

import pyarrow.parquet as parquet
import pytest

from edgellm.collectors.mock import MockCollector
from edgellm.core.schema import ExperimentSpec, PluginSpec, Record, RunManifest
from edgellm.experiment import Experiment
from edgellm.runtimes.mock import MockRuntime
from edgellm.storage.artifacts import ResultStore

ROOT = Path(__file__).resolve().parents[2]


def experiment(tmp_path):
    path = ROOT / "configs/experiments/mock_2x2.yaml"
    spec = ExperimentSpec.from_file(path).model_copy(update={"results_dir": tmp_path})
    return Experiment(spec, path.parent)


def raw(directory):
    return {p: p.read_bytes() for p in (directory / "runs").rglob("*") if p.is_file()}


def test_mock_matrix_completes_all_profiles_and_replays_index(tmp_path):
    app = experiment(tmp_path)
    directory, feedback, recommendation = app.run()
    assert len(feedback.trials) == 4
    assert all(trial.status == "COMPLETED" and len(trial.run_ids) == 2 and trial.simulated for trial in feedback.trials)
    assert recommendation.status == "SIMULATED_SELECTION"
    manifests = [RunManifest.model_validate_json(path.read_text()) for path in (directory / "runs").glob("*/manifest.json")]
    assert Counter(manifest.spec.profile for manifest in manifests) == {"benchmark": 8, "deep_profile": 4}
    deep = {manifest.run_id for manifest in manifests if manifest.spec.profile == "deep_profile"}
    assert set(recommendation.evidence_run_ids).isdisjoint(deep)
    for run_id in deep:
        assert (directory / "runs" / run_id / "traces/native/trace/fixture.trace").is_file()
        assert (directory / "runs" / run_id / "telemetry.jsonl").read_text()
    assert parquet.ParquetFile(directory / "analysis/trials.parquet").metadata.num_rows == 4
    saved = raw(directory)
    (directory / "runs.sqlite").unlink()
    directory, resumed, repeat_recommendation = app.run()
    assert resumed == feedback and repeat_recommendation == recommendation
    assert raw(directory) == saved


def test_recovery_preserves_unfinished_raw_and_resumes_missing_slots(tmp_path):
    app = experiment(tmp_path)
    store = ResultStore(tmp_path, app.spec.experiment_id)
    dataset, _ = app.dataset.snapshot()
    candidate = next(iter(app.planner.space()))
    spec = next(app.planner.runs(candidate))
    with store.exclusive():
        store.register(candidate)
        store.record_proposal(candidate)
        intent = RunManifest(
            run_id="r-crash", spec=spec, started_at="2026-11-22T00:00:00+00:00",
            finished_at="2026-11-22T00:00:00+00:00", status="INTERRUPTED",
            dataset=dataset, simulated=True,
        )
        staging = store.begin(intent)
        staging.append("events.jsonl", {"fixture": "partial evidence"})
    directory, summary, _ = app.run()
    recovered = directory / "runs/r-crash"
    assert json.loads((recovered / "manifest.json").read_text())["status"] == "INTERRUPTED"
    assert json.loads((recovered / "events.jsonl").read_text())["fixture"] == "partial evidence"
    assert all(trial.status == "COMPLETED" for trial in summary.trials)
    assert len(tuple((directory / "runs").glob("*/manifest.json"))) == 13


def test_extension_profile_retries_only_failed_slots(tmp_path):
    class FailsOnce(MockCollector):
        failed = False

        def stop(self):
            if not self.failed:
                self.failed = True
                raise RuntimeError("collector fixture failed")
            return super().stop()

    app = experiment(tmp_path)
    fixture = FailsOnce()
    app.registry.register("collector", "test_extension", Record, lambda settings, base: fixture)
    spec = app.spec.model_copy(update={
        "collectors": {**app.spec.collectors, "trace": PluginSpec(name="test_extension")},
    })
    changed = Experiment(spec, app.base, registry=app.registry)
    directory, feedback, _ = changed.run()
    assert sum("profiles" in trial.missing for trial in feedback.trials) == 1
    saved = raw(directory)
    # Resume does not retry permanent failures unless the caller asks.
    changed.run()
    assert raw(directory) == saved
    _, recovered, _ = changed.run(retry_failed=True)
    assert all("profiles" not in trial.missing for trial in recovered.trials)
    assert len(tuple((directory / "runs").glob("*/manifest.json"))) == 13
    assert all(path.read_bytes() == content for path, content in saved.items())


def test_runtime_gets_no_reference_answers_and_intrusive_collectors_are_rejected(tmp_path):
    class BlindRuntime(MockRuntime):
        def infer(self, sample, emit):
            assert not sample.reference
            return super().infer(sample, emit)

    app = experiment(tmp_path)
    app.registry.register("runtime", "blind", Record, lambda settings, base: BlindRuntime())
    spec = app.spec.model_copy(update={"runtimes": {"mock": PluginSpec(name="blind")}})
    validated = Experiment(spec, app.base, registry=app.registry)
    assert all(trial.status == "COMPLETED" for trial in validated.run()[1].trials)
    profiles = dict(spec.profiles)
    profiles["benchmark"] = profiles["benchmark"].model_copy(update={"collectors": ("trace",)})
    rejected = Experiment(spec.model_copy(update={"profiles": profiles}), app.base, registry=app.registry)
    with pytest.raises(ValueError, match="intrusive collectors"):
        rejected.run()
