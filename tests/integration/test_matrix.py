import json
from collections import Counter
from pathlib import Path

import pyarrow.parquet as parquet
import pytest

from edgellm.collectors.mock import MockCollector
from edgellm.core.schema import DumpSettings, ExperimentSpec, PluginSpec, Record, RunManifest, RunProfile
from edgellm.datasets.synthetic import SyntheticDataset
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


def test_quality_dump_keeps_selected_raw_answers_and_all_scores_on_resume(tmp_path):
    class SixSamples(SyntheticDataset):
        def snapshot(self):
            dataset, (sample,) = super().snapshot()
            cases = tuple(sample.model_copy(update={"sample_id": f"sample/{i}", "task": "a" if i < 3 else "b"})
                          for i in range(6))
            return dataset.model_copy(update={"sample_ids": tuple(row.sample_id for row in cases)}), cases

    app = experiment(tmp_path)
    app.registry.register("dataset", "six_cases", Record, lambda settings, base: SixSamples())
    spec = app.spec.model_copy(update={"dataset": PluginSpec(name="six_cases"),
                                     "dump": DumpSettings(full_ratio_by_task={"a": 1/3, "b": 0}),
                                     "profiles": {**app.spec.profiles, "quality": RunProfile(contributes_to_quality=True)}})
    app = Experiment(spec, app.base, registry=app.registry)
    directory, summary, recommendation = app.run()
    selected = set()
    for path in (directory / "runs").glob("*/manifest.json"):
        manifest = RunManifest.model_validate_json(path.read_text())
        if manifest.spec.profile != "quality":
            continue
        retained = manifest.start_conditions["dump"]["full_sample_ids"]
        assert len(retained) == 1 and int(retained[0].split("/")[1]) < 3
        selected.update(retained)
        assert [json.loads(line)["sample_id"] for line in (path.parent / "outputs.jsonl").read_text().splitlines()] == retained
        assert len((path.parent / "quality_scores.jsonl").read_text().splitlines()) == 6
    assert len(selected) == 1 and all(row.quality["eligible_count"] == 6 for row in summary.trials)
    assert app.run()[1:] == (summary, recommendation)


def test_only_last_rocprof_repeat_keeps_raw_but_all_feed_diagnostics(tmp_path):
    class TraceFixture(MockCollector):
        def start(self):
            self.path.with_name("x_kernel_trace.csv").write_text(
                "Agent_Id,Queue_Id,Start_Timestamp,End_Timestamp\n0,0,100,200\n")

    app = experiment(tmp_path)
    profiles = {**app.spec.profiles, "deep_profile": RunProfile(
        schedule="diagnostic", repeats=3, collectors=("trace",), score_quality=False)}
    spec = app.spec.model_copy(update={"dump": DumpSettings(), "profiles": profiles,
                                     "collectors": {**app.spec.collectors, "trace": PluginSpec(name="rocprofv3")}})
    app = Experiment(spec, app.base, registry=app.registry)
    dataset, samples, store, archive = app.components()
    from edgellm.core.runner import execute_run
    from edgellm.analysis.diagnostics import summarize_diagnostics

    candidate = app.planner.space()[0]
    manifests = [execute_run(run, store, dataset, samples, app.runtimes["mock"], {"trace": TraceFixture()},
                             simulated=True, retain=archive.retain)
                 for run in app.planner.runs(candidate, "diagnostic")]
    for repeat, manifest in enumerate(manifests):
        archive.observations(manifest)
        directory = store.runs_dir / manifest.run_id
        assert (directory / "rocprof_summary.json").exists() is (repeat < 2)
        assert (directory / "traces/native/trace/x_kernel_trace.csv").exists() is (repeat == 2)
    summary = summarize_diagnostics(store.runs_dir, [run.run_id for run in manifests], ())
    kernel = next(row for row in summary["features"] if row["signal"] == "kernel_count")
    assert summary["repeats"] == 3 and kernel["evidence_run_ids"] == [run.run_id for run in manifests]
