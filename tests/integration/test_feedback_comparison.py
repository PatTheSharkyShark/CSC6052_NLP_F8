import json

import pytest
import yaml
from pydantic import ValidationError

from edgellm.analysis.configuration_impact import AxisInterpretation
from edgellm.cli import main
from edgellm.explorer.local_advisor import LocalAdvisor, ParameterReply


@pytest.mark.parametrize("with_impact", (False, True))
def test_both_feedback_policies_share_seed_artifacts_and_replay(tmp_path, monkeypatch, capsys, with_impact):
    prompts = []
    interpretations = []

    def propose(self, render_prompt, log_path, *, response_model):
        payload = json.loads(render_prompt(len, 100_000).split("\n", 1)[1])
        if issubclass(response_model, AxisInterpretation):
            assert all((tmp_path / f"results/comparison_fixture/{arm}/comparison_fixture/analysis/feedback_stop.json").is_file()
                       for arm in ("llm_guided_search", "heuristic_local_search"))
            interpretations.append(payload["axis"])
            pair = payload["pairs"][0]
            claim = f"{pair['id']}/{next(iter(pair['effects']))}"
            items = response_model.model_json_schema()["properties"]["claims"]["items"]
            allowed = {f"{p['id']}/{metric}" for p in payload["pairs"] for metric in p["effects"]}
            assert set(items.get("enum", [items.get("const")])) == allowed
            with pytest.raises(ValidationError):
                response_model(claims=(claim + "/tpot_ms",))
            with pytest.raises(ValidationError):
                response_model(claims=(claim, claim))
            return response_model(claims=(claim,))
        assert response_model is ParameterReply
        number = payload["round"]
        assert "options" not in payload and payload["legal_pool_size"] == 36 - 9 * number
        prompts.append(payload)
        parents = payload["measured_candidates"]
        assert len(parents) == 9 * number
        previous = set(payload["previous_round_candidate_ids"])
        if number > 1:
            assert len(previous) == 9
            for parent in parents:
                if parent["candidate_id"] in previous:
                    assert parent["diagnostics"]["repeats"] == 1
                    assert parent["diagnostics"]["evidence_run_ids"]

        def configuration(parameters):
            return parameters["quantization"], parameters["decoding"], parameters["threads"]

        seen = {configuration(parent["parameters"]) for parent in parents}
        tags = {parent["parent"]: parent["parameters"] for parent in parents}
        for event in payload["prior_attempts"]:
            if event["accepted"]:
                seen.add(configuration({**tags[event["parent"]], **event["changes"]}))
        suggestions = []
        for parent in parents:
            for threads in payload["allowed_axes"]["threads"]:
                changed = configuration({**parent["parameters"], "threads": threads})
                if changed not in seen:
                    suggestions.append({"parent": parent["parent"], "changes": {"threads": threads},
                                        "rationale": "Test other threads"})
                    seen.add(changed)
                    break
            if len(suggestions) >= payload["max_proposals"]:
                break
        if len(prompts) == 1:
            suggestions[1] = {"parent": parents[0]["parent"], "changes": {"max_output_tokens": 128},
                              "rationale": "Invalid"}
        return ParameterReply.model_validate({
            "observations": ["Measured parent candidates"], "bottleneck_hypotheses": ["Thread scaling"],
            "conclusions": ["Test unseen settings"], "uncertainties": ["Scaling is unverified"],
            "proposals": [{**item, "expected_impact": "Lower TPOT",
                           "validation_focus": "Compare TPOT and pass rate"} for item in suggestions],
        })

    monkeypatch.setattr(LocalAdvisor, "propose", propose)
    config = tmp_path / "comparison.yaml"
    config.write_text(yaml.safe_dump({
        "experiment_id": "comparison_fixture", "results_dir": str(tmp_path / "results"), "simulated": True,
        "dataset": {"name": "synthetic"},
        "workloads": {"speed": {"name": "synthetic"}},
        "runtimes": {"mock": {"name": "mock"}}, "collectors": {"trace": {"name": "mock"}},
        "evaluators": [{"name": "tinymmlu"}], "analyzers": [{"name": "native_performance"}],
        "search": {"name": "llm_guided_search", "settings": {
            "max_rounds": 3, "trace_followups": True, "impact_report": with_impact,
            "advisor": {"binary": "/unused", "revision": "1" * 40, "model": {
                "model_id": "fixture", "artifact_repo": "fixture", "revision": "fixture", "quantization": "fixture",
                "path": "/unused", "sha256": "1" * 64,
            }},
        }},
        "fixed": {"runtime": "mock", "backend": "rocm", "max_output_tokens": 256},
        "matrix": {"quantization": ["Q8_0", "Q4_K_M", "IQ2_XS"],
                   "decoding": ["standard", "ngram_simple", "draft_simple"], "threads": [4, 8, 12, 16]},
        "profiles": {
            "benchmark": {"workload": "speed", "contributes_to_comparison": True, "score_quality": False},
            "quality": {"contributes_to_quality": True},
            "diagnostic": {"workload": "speed", "schedule": "diagnostic", "collectors": ["trace"], "score_quality": False},
        },
        "goal": {"objectives": [{"metric": "decode_tps", "direction": "max"}],
                 "constraints": [{"metric": "overall_pass_rate", "operator": ">=", "value": 0.9}]},
    }), encoding="utf-8")
    assert main(["compare-feedback", str(config)]) == 0, capsys.readouterr()
    assert [prompt["round"] for prompt in prompts] == [1, 1, 2, 3]
    root = tmp_path / "results/comparison_fixture"
    report = json.loads((root / "comparison.json").read_text())
    arms = report["policies"]
    for arm in arms.values():
        assert [row["evaluated"] for row in arm["trajectory"]] == [9, 18, 27, 36]
        assert arm["accepted_anchors"] == 6
    assert arms["llm_guided_search"]["proposed_anchors"] == 7
    assert arms["heuristic_local_search"]["proposed_anchors"] == 6
    baseline = json.loads((root / "round0_snapshot.json").read_text())
    histories = []
    for name in arms:
        directory = root / name / "comparison_fixture"
        assert json.loads((directory / "round0_snapshot.json").read_text()) == baseline
        histories.append({p.parent.name for p in (directory / "runs").glob("*/manifest.json")})
    assert histories[0] & histories[1] == baseline["raw_runs"].keys()
    if with_impact:
        assert set(interpretations) == {"quantization", "decoding", "threads"}
        impact = root / "configuration_impact_report.md"
        assert (root / "configuration_impact_evidence.json").is_file()
        initial_report = impact.read_bytes()
    initial_calls = len(interpretations)
    assert main(["compare-feedback", str(config)]) == 0
    assert main(["compare-feedback", str(config), "--report-only"]) == 0
    assert len(interpretations) == initial_calls
    if with_impact:
        assert impact.read_bytes() == initial_report
    assert len(prompts) == 4

    spec = yaml.safe_load(config.read_text())
    spec["search"]["name"] = "heuristic_local_search"
    config.write_text(yaml.safe_dump(spec), encoding="utf-8")
    assert main(["run", str(config)]) == 0
    assert len(prompts) == 4
    from edgellm.dashboard.export import _branch
    from edgellm.core.schema import ExperimentSpec
    path = root / "heuristic_local_search" / root.name
    branch = _branch(path, str, None, ExperimentSpec.from_file(config))
    assert branch["trajectory"] == arms["heuristic_local_search"]["trajectory"]
    assert branch["rounds"][1]["incumbent_source"].endswith("/analysis/policy_result.json")
