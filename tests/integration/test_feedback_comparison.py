import json

import yaml

from edgellm.cli import main
from edgellm.explorer.local_advisor import LocalAdvisor, ParameterReply


def test_both_feedback_policies_share_seed_artifacts_and_replay(tmp_path, monkeypatch, capsys):
    prompts = []

    def propose(self, render_prompt, log_path, *, response_model):
        assert response_model is ParameterReply
        payload = json.loads(render_prompt(len, 100_000).split("\n", 1)[1])
        assert "options" not in payload and payload["legal_pool_size"] == 9
        prompts.append(payload)
        first, second = payload["measured_candidates"][:2]
        parent = first if len(prompts) == 1 else second
        threads = 16 if parent["parameters"]["threads"] == 4 else 4
        suggestions = [{"parent": parent["parent"], "changes": {"threads": threads}, "rationale": "Test other threads"}]
        if len(prompts) == 1:
            suggestions.append({"parent": parent["parent"], "changes": {"max_output_tokens": 128}, "rationale": "Invalid"})
        return ParameterReply.model_validate({"proposals": suggestions})

    monkeypatch.setattr(LocalAdvisor, "propose", propose)
    config = tmp_path / "comparison.yaml"
    config.write_text(yaml.safe_dump({
        "experiment_id": "comparison_fixture", "results_dir": str(tmp_path / "results"), "simulated": True,
        "dataset": {"name": "synthetic"},
        "workloads": {"speed": {"name": "synthetic"}},
        "runtimes": {"mock": {"name": "mock"}}, "collectors": {"trace": {"name": "mock"}},
        "evaluators": [{"name": "tinymmlu"}], "analyzers": [{"name": "native_performance"}],
        "search": {"name": "llm_guided_search", "settings": {
            "max_rounds": 1, "trace_followups": True,
            "advisor": {"binary": "/unused", "revision": "1" * 40, "model": {
                "model_id": "fixture", "artifact_repo": "fixture", "revision": "fixture", "quantization": "fixture",
                "path": "/unused", "sha256": "1" * 64,
            }},
        }},
        "fixed": {"runtime": "mock", "backend": "rocm", "max_output_tokens": 256},
        "matrix": {"quantization": ["Q8_0", "Q4_K_M", "IQ2_XS"],
                   "decoding": ["standard", "ngram_simple", "draft_simple"], "threads": [4, 16]},
        "profiles": {
            "benchmark": {"workload": "speed", "contributes_to_comparison": True, "score_quality": False},
            "quality": {"contributes_to_quality": True},
            "diagnostic": {"workload": "speed", "schedule": "diagnostic", "collectors": ["trace"], "score_quality": False},
        },
        "goal": {"objectives": [{"metric": "decode_tps", "direction": "max"}],
                 "constraints": [{"metric": "overall_pass_rate", "operator": ">=", "value": 0.9}]},
    }), encoding="utf-8")
    assert main(["compare-feedback", str(config)]) == 0, capsys.readouterr()
    assert len(prompts) == 2
    root = tmp_path / "results/comparison_fixture"
    report = json.loads((root / "comparison.json").read_text())
    arms = report["policies"]
    for arm in arms.values():
        assert [row["evaluated"] for row in arm["trajectory"]] == [9, 18]
        assert arm["accepted_anchors"] == 2
    assert arms["llm_guided_search"]["proposed_anchors"] == 3
    assert arms["heuristic_local_search"]["proposed_anchors"] == 2
    baseline = json.loads((root / "round0_snapshot.json").read_text())
    histories = []
    for name in arms:
        directory = root / name / "comparison_fixture"
        assert json.loads((directory / "round0_snapshot.json").read_text()) == baseline
        histories.append({p.parent.name for p in (directory / "runs").glob("*/manifest.json")})
    assert histories[0] & histories[1] == baseline["raw_runs"].keys()
    assert main(["compare-feedback", str(config)]) == 0
    assert main(["compare-feedback", str(config), "--report-only"]) == 0
    assert len(prompts) == 2

    spec = yaml.safe_load(config.read_text())
    spec["search"]["name"] = "heuristic_local_search"
    config.write_text(yaml.safe_dump(spec), encoding="utf-8")
    assert main(["run", str(config)]) == 0
    assert len(prompts) == 2
