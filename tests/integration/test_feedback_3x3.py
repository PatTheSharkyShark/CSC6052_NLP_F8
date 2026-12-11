import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from edgellm.collectors.mock import MockCollector
from edgellm.core.schema import ExperimentSpec, Record, TelemetrySample
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import AdvisorReply
from edgellm.explorer.search import FeedbackSearchSettings, GridThenAdvisor, fit_advisor_prompt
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
    promoted_candidate_id = None
    interrupt_diagnostic = False

    def load_candidate(self, run, artifacts):
        self.profile = run.profile
        self.repeat = run.repeat
        self.candidate_id = run.candidate_id
        return super().load_candidate(run, artifacts)

    def infer(self, sample, emit):
        output = super().infer(sample, emit)
        if self.profile == "diagnostic":
            if self.interrupt_diagnostic and self.candidate_id == self.promoted_candidate_id and self.repeat == 1:
                self.interrupt_diagnostic = False
                raise KeyboardInterrupt
            return output.model_copy(update={"native": {**output.native, "decode_tps": 9999}})
        if self.candidate_id == self.promoted_candidate_id:
            return output.model_copy(update={"native": {**output.native, "decode_tps": 90}})
        if self._parameters["threads"] != 8:
            return output.model_copy(update={"native": {**output.native, "decode_tps": output.native["decode_tps"] - 1}})
        return output


class FixtureGpuCollector(MockCollector):
    def stop(self):
        return (TelemetrySample(
            name="gpu_activity", timestamp_ns=1, clock="synthetic", source="mock",
            value=73, unit="%", domain="synthetic",
        ),)


@pytest.mark.parametrize(("stable_rounds", "promotion_round", "expected_streaks", "stop_reason", "budget"), [
    (2, None, [1, 2], "stable_winner", {}),
    (None, 3, [1, 2, 1, 2, 3], "stable_winner", {}),
    (20, None, list(range(1, 10)), "no_legal_candidates", {}),
    (3, None, [1, 2, 3], "stable_winner", {"max_rounds": 5, "stop_on_stable_with_budget": True}),
    (6, None, [1, 2, 3, 4, 5], "budget_limit", {"max_rounds": 5, "stop_on_stable_with_budget": True}),
    (1, None, [1, 2], "legacy_budget", {"max_rounds": 2}),
])
def test_feedback_convergence_and_independent_confirmation(
    tmp_path, stable_rounds, promotion_round, expected_streaks, stop_reason, budget,
):
    config = ROOT / "configs/experiments/feedback_3x3.yaml"
    spec = ExperimentSpec.from_file(config)
    raw_settings = {key: value for key, value in spec.search.settings.items() if key != "stable_winner_rounds"}
    if stable_rounds is not None:
        raw_settings["stable_winner_rounds"] = stable_rounds
    settings = FeedbackSearchSettings.model_validate({**raw_settings, **budget})
    runtime = MockTraceTiming()
    received = []
    holdout_calls = []
    expected_rounds = len(expected_streaks)

    class CountHeldOut(HeldOutFixture):
        def snapshot(self):
            holdout_calls.append(len(received))
            return super().snapshot()

    def advisor(render_prompt, log_path):
        prompt = render_prompt(len, 100_000)
        payload = json.loads(prompt.split("\n", 1)[1])
        assert "heldout/private-fixture" not in prompt and "reference" not in prompt
        received.append(payload)
        if len(received) == promotion_round:
            runtime.promoted_candidate_id = payload["options"][0]["candidate_id"]
            runtime.interrupt_diagnostic = True
        ids = [item["option_id"] for item in payload["options"][:2]]
        return AdvisorReply.model_validate({"proposals": [
            {"candidate_id": key, "rationale": "Compare selected knobs"} for key in (*ids, ids[0])
        ]})

    search = GridThenAdvisor(settings, config.parent)
    search.advisor = SimpleNamespace(active=False, pid=98765, propose=advisor)
    registry = default_registry()
    registry.register("search", "fixture_advisor", Record, lambda settings, base: search)
    registry.register("dataset", "fixture_heldout", Record, lambda settings, base: CountHeldOut())
    registry.register("runtime", "fixture_runtime", Record, lambda settings, base: runtime)
    registry.register("collector", "fixture_gpu", Record, lambda settings, base: FixtureGpuCollector())
    spec = ExperimentSpec.model_validate({
        "experiment_id": "feedback_fixture", "results_dir": str(tmp_path), "simulated": True,
        "search": {"name": "fixture_advisor"}, "dataset": {"name": "synthetic"},
        "workloads": {"speed": {"name": "synthetic"}, "held": {"name": "fixture_heldout"}},
        "runtimes": {"mock": {"name": "fixture_runtime"}},
        "collectors": {"trace": {"name": "fixture_gpu"}},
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
    if promotion_round:
        with pytest.raises(KeyboardInterrupt):
            app.run()
        assert len(received) == promotion_round and not holdout_calls
    directory, feedback, recommendation = app.run()
    assert len(received) == expected_rounds and len(feedback.trials) == 9 + 2 * expected_rounds
    assert [row["round"] for row in received] == list(range(1, expected_rounds + 1))
    stop_file = directory / "analysis/feedback_stop.json"
    summary = json.loads(stop_file.read_text())
    assert summary["stop_reason"] == stop_reason
    assert [row["stable_winner_rounds"] for row in summary["rounds"]] == expected_streaks
    log_path = directory / "run.log.md"
    run_log = log_path.read_text()
    assert run_log.count("| Configuration / metric |") == expected_rounds + 2
    assert "## Round 0 · Initial matrix" in run_log
    assert "## Final confirmation · VALIDATED" in run_log
    assert recommendation.selected_candidate_id not in run_log
    for number in range(expected_rounds + 1):
        section = run_log.split(f"## Round {number} · ", 1)[1].split("\n\n", 2)[1]
        table = [line.strip("| ").split(" | ") for line in section.splitlines()]
        assert all(len(row) == 1 + 9 + 2 * number for row in table)
        rows = {row[0]: row[1:] for row in table[2:]}
        assert rows["Development pass rate"] == ["100.0%"] * (9 + 2 * number)
        if number:
            assert rows["Measurement round"][:9] == ["Round 0 (reused)"] * 9
            assert rows["Measurement round"][-2:] == [f"Round {number} (new)"] * 2
            assert rows["Trace runs"][-2:] == ["3", "3"]
            assert all(threads in {"4", "12"} for threads in rows["Threads"][-2:])
    if promotion_round:
        assert summary["rounds"][0]["winner_candidate_id"] != recommendation.selected_candidate_id
        assert summary["rounds"][promotion_round - 1]["winner_candidate_id"] == recommendation.selected_candidate_id
    assert all(trial.status == "COMPLETED" and len(trial.run_ids) == 5 for trial in feedback.trials)
    assert max(trial.metrics["decode_tps"] for trial in feedback.trials) < 9999
    assert recommendation.status == "VALIDATED" and len(recommendation.confirmation_run_ids) == 2
    assert recommendation.confirmation_metrics["overall_pass_rate"] == 1
    assert holdout_calls == [expected_rounds]
    matrix = json.loads((directory / "analysis/configuration_map.json").read_text())
    assert len(matrix) == 9 and all(cell["overall_pass_rate"] == 1 for cell in matrix)
    manifests = [json.loads(path.read_text()) for path in (directory / "runs").glob("*/manifest.json")]
    assert all(item["advisor_active"] is False for item in manifests)
    diagnostics = {
        item["run_id"]: item["spec"]["candidate_id"] for item in manifests
        if item["spec"]["profile"] == "diagnostic" and item["status"] == "COMPLETED"
    }
    assert not received[0]["previous_round_candidate_ids"]
    assert all(len(trial.diagnostics["evidence_run_ids"]) == 3
               for trial in feedback.trials if trial.candidate_id in diagnostics.values())
    previous_batches = []
    previous_history = []
    for number, payload in enumerate(received, 1):
        record = json.loads((directory / f"advisor_rounds/{number:02}.json").read_text())
        assert record["feedback"] == payload
        history = payload["test_history"]
        assert history["oldest_rows_omitted"] == 0
        rows = [dict(zip(history["columns"], row, strict=True)) for row in history["rows"]]
        assert len(rows) == 9 + (number - 1) * 2
        assert rows[:len(previous_history)] == previous_history
        assert all(row["decode_tps"] is not None
                   and row["overall_pass_rate"] == history["metric_divisors"]["overall_pass_rate"] for row in rows)
        if number > 1:
            assert all(row["round"] == number - 1 and row["trace_repeats"] == 3 for row in rows[-2:])
            for row in rows[-2:]:
                backend, _ = history["cells"][row["cell"]]
                assert row["trace_median"] == (73 if backend == "vulkan" else None)
        previous_history = rows
        if number > 1:
            assert payload["previous_round_candidate_ids"] == previous_batches[-1]
            evidence = {trial["candidate_id"]: trial["diagnostics"] for trial in payload["measured_candidates"]}
            for candidate_id in previous_batches[-1]:
                diagnostic = evidence[candidate_id]
                assert diagnostic["features"][0]["signal"] == "gpu_activity_peak_pct"
                assert diagnostic["features"][0]["median"] == 73
                assert len(diagnostic["evidence_run_ids"]) == 3
                assert all(diagnostics[run_id] == candidate_id for run_id in diagnostic["evidence_run_ids"])
        previous_batches.append(["c-" + proposal["proposal_id"][2:] for proposal in record["proposals"]])
    assert all(list(diagnostics.values()).count(candidate_id) == 3
               for batch in previous_batches for candidate_id in batch)
    if promotion_round:
        assert any(item["spec"]["profile"] == "diagnostic" and item["status"] == "INTERRUPTED" for item in manifests)
    fingerprints = {(item["run_id"], item["status"]) for item in manifests}
    app.run()
    assert len(received) == expected_rounds
    assert log_path.read_text() == run_log
    assert json.loads(stop_file.read_text()) == summary
    assert {(m["run_id"], m["status"]) for m in
            (json.loads(path.read_text()) for path in (directory / "runs").glob("*/manifest.json"))} == fingerprints


def test_advisor_context_drops_only_oldest_rows_and_protects_latest_trace():
    payload = {
        "test_history": {"rows": [[number] for number in range(8)]},
        "previous_round_candidate_ids": ["latest-a", "latest-b"],
        "measured_candidates": [{"candidate_id": cid} for cid in ("baseline", "latest-a", "latest-b")],
    }

    def count(prompt):
        data = json.loads(prompt.split("\n", 1)[1])
        return 10 * len(data["test_history"]["rows"])

    budget = {}
    prompt = fit_advisor_prompt("instructions", payload, count, 35, budget)
    assert json.loads(prompt.split("\n", 1)[1]) == payload
    assert payload["test_history"] == {"rows": [[5], [6], [7]], "total_rows": 8, "oldest_rows_omitted": 5}
    assert [item["candidate_id"] for item in payload["measured_candidates"]] == ["latest-a", "latest-b"]
    assert budget == {"input_tokens": 30, "input_token_limit": 35, "oldest_rows_omitted": 5}
    with pytest.raises(ValueError, match="cannot fit the latest evidence"):
        fit_advisor_prompt("instructions", payload, count, 15, {})
