import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import yaml

from edgellm.core.schema import ExperimentSpec, Record
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import AdvisorReply
from edgellm.explorer.search import FeedbackSearchSettings, GridThenAdvisor
from edgellm.datasets.synthetic import SyntheticDataset
from edgellm.plugins import default_registry
from edgellm.runtimes.mock import MockRuntime

ROOT = Path(__file__).resolve().parents[2]


def test_pinned_workload_has_fifty_disjoint_ids_and_expected_counts():
    manifest = yaml.safe_load((ROOT / "configs/mlperf_derived_50.yaml").read_text())
    split_ids = {
        split: {f"{kind}/{key}" for kind, ids in tasks.items() for key in ids}
        for split, tasks in manifest["splits"].items()
    }
    assert len(split_ids["development"]) == 40 and len(split_ids["held_out"]) == 10
    assert split_ids["development"].isdisjoint(split_ids["held_out"])
    counts = Counter(item.split("/")[0] for item in set.union(*split_ids.values()))
    assert counts == {"tinymmlu": 20, "summarization": 15, "bfcl": 10, "ifeval": 4, "image": 1}


class HeldOutFixture(SyntheticDataset):
    def manifest(self):
        dataset, _ = super().snapshot()
        return dataset.model_copy(update={
            "split": "held_out", "sample_ids": ("heldout/private-fixture",), "fingerprint": "heldout",
        })

    def snapshot(self):
        _, (sample,) = super().snapshot()
        return self.manifest(), (sample.model_copy(update={"sample_id": "heldout/private-fixture"}),)


class MockTraceTiming(MockRuntime):
    def load_candidate(self, run, artifacts):
        self.profile = run.profile
        return super().load_candidate(run, artifacts)

    def infer(self, sample, emit):
        output = super().infer(sample, emit)
        if self.profile == "diagnostic":
            return output.model_copy(update={"native": {**output.native, "decode_tps": 9999}})
        return output


def test_nine_cells_two_feedback_rounds_and_independent_confirmation(tmp_path):
    config = ROOT / "configs/experiments/feedback_3x3.yaml"
    spec = ExperimentSpec.from_file(config)
    settings = FeedbackSearchSettings.model_validate(spec.search.settings).model_copy(update={"max_rounds": 2})
    received = []
    holdout_calls = []

    class CountHeldOut(HeldOutFixture):
        def snapshot(self):
            holdout_calls.append(len(received))
            return super().snapshot()

    def advisor(prompt, log_path):
        payload = json.loads(prompt.split("\n", 1)[1])
        assert "heldout/private-fixture" not in prompt and "reference" not in prompt
        received.append(payload)
        ids = [item["option_id"] for item in payload["options"][:2]]
        return AdvisorReply.model_validate({"proposals": [
            {"candidate_id": key, "rationale": "Compare selected knobs"} for key in (*ids, ids[0])
        ]})

    search = GridThenAdvisor(settings, config.parent)
    search.advisor = SimpleNamespace(active=False, pid=98765, propose=advisor)
    registry = default_registry()
    registry.register("search", "fixture_advisor", Record, lambda settings, base: search)
    registry.register("dataset", "fixture_heldout", Record, lambda settings, base: CountHeldOut())
    registry.register("runtime", "fixture_runtime", Record, lambda settings, base: MockTraceTiming())
    spec = ExperimentSpec.model_validate({
        "experiment_id": "feedback_fixture", "results_dir": str(tmp_path), "simulated": True,
        "search": {"name": "fixture_advisor"}, "dataset": {"name": "synthetic"},
        "workloads": {"speed": {"name": "synthetic"}, "held": {"name": "fixture_heldout"}},
        "runtimes": {"mock": {"name": "fixture_runtime"}},
        "collectors": {"trace": {"name": "mock"}},
        "evaluators": [{"name": "tinymmlu"}], "analyzers": [{"name": "native_performance"}],
        "fixed": {"runtime": "mock", "threads": 8}, "matrix": spec.matrix,
        "followup_matrix": {"threads": [4, 8, 12]},
        "profiles": {
            "benchmark": {"workload": "speed", "repeats": 5, "contributes_to_comparison": True, "score_quality": False},
            "quality": {"contributes_to_quality": True},
            "diagnostic": {"schedule": "diagnostic", "collectors": ["trace"], "workload": "speed",
                           "repeats": 3, "score_quality": False},
            "confirmation_benchmark": {"schedule": "confirmation", "workload": "speed", "score_quality": False},
            "confirmation_quality": {"schedule": "confirmation", "workload": "held"},
        },
        "goal": {"objectives": [{"metric": "decode_tps", "direction": "max"}],
                 "constraints": [{"metric": "overall_pass_rate", "operator": ">=", "value": 0.9}]},
    })
    app = Experiment(spec, config.parent, registry=registry)
    directory, feedback, recommendation = app.run()
    assert len(received) == 2 and len(feedback.trials) == 13
    assert {row["round"] for row in received} == {1, 2}
    assert all(trial.status == "COMPLETED" and len(trial.run_ids) == 5 for trial in feedback.trials)
    assert max(trial.metrics["decode_tps"] for trial in feedback.trials) < 9999
    assert recommendation.status == "VALIDATED" and len(recommendation.confirmation_run_ids) == 2
    assert recommendation.confirmation_metrics["overall_pass_rate"] == 1
    assert holdout_calls == [2]
    matrix = json.loads((directory / "analysis/configuration_map.json").read_text())
    assert len(matrix) == 9 and all(cell["overall_pass_rate"] == 1 for cell in matrix)
    manifests = [json.loads(path.read_text()) for path in (directory / "runs").glob("*/manifest.json")]
    assert all(item["advisor_active"] is False for item in manifests)
    assert sum(item["spec"]["profile"] == "diagnostic" for item in manifests) in {3, 6, 9}
    fingerprints = {(item["run_id"], item["status"]) for item in manifests}
    app.run()
    assert len(received) == 2
    assert {(m["run_id"], m["status"]) for m in
            (json.loads(path.read_text()) for path in (directory / "runs").glob("*/manifest.json"))} == fingerprints
