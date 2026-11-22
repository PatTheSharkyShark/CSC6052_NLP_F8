import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec, Record
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import AdvisorReply
from edgellm.explorer.map_elites import MapElitesAdvisor, MapElitesSettings, niche
from edgellm.plugins import default_registry


ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "configs/experiments/feedback_m108_n27.yaml"


@pytest.mark.parametrize(("exclude", "expected_batches"), [
    ([], [9, 9]),
    ([{"threads": 16, "quantization": "Q8_0"}, {"threads": 16, "quantization": "Q4_K_M"}], [9, 3]),
])
def test_map_elites_replays_two_anchors_and_expands_across_niches(tmp_path, exclude, expected_batches):
    production = ExperimentSpec.from_file(CONFIG)
    settings = MapElitesSettings.model_validate(production.search.settings)
    search = MapElitesAdvisor(settings, CONFIG.parent)
    received = []

    def advisor(render_prompt, log_path):
        payload = json.loads(render_prompt(len, 100_000).split("\n", 1)[1])
        received.append(payload)
        return AdvisorReply.model_validate({"proposals": [
            {"candidate_id": option["option_id"], "rationale": "Test nearest elite neighbor"}
            for option in payload["options"][:2]
        ]})

    search.advisor = SimpleNamespace(active=False, pid=42, propose=advisor)
    registry = default_registry()
    registry.register("search", "fixture_map", Record, lambda settings, base: search)
    spec = ExperimentSpec.model_validate({
        "experiment_id": "map_fixture", "results_dir": str(tmp_path),
        "search": {"name": "fixture_map"}, "simulated": True,
        "dataset": {"name": "synthetic"}, "workloads": {"speed": {"name": "synthetic"}},
        "runtimes": {"mock": {"name": "mock"}}, "collectors": {"trace": {"name": "mock"}},
        "evaluators": [{"name": "tinymmlu"}], "analyzers": [{"name": "native_performance"}],
        "fixed": {"runtime": "mock", "backend": "rocm"},
        "matrix": {key: production.matrix[key] for key in ("quantization", "decoding", "threads")},
        "exclude": exclude,
        "profiles": {
            "benchmark": {"workload": "speed", "contributes_to_comparison": True, "score_quality": False},
            "quality": {"contributes_to_quality": True},
            "diagnostic": {"workload": "speed", "schedule": "diagnostic", "repeats": 3,
                           "collectors": ["trace"], "score_quality": False},
        },
        "goal": {"objectives": [{"metric": "decode_tps", "direction": "max"}],
                 "constraints": [{"metric": "overall_pass_rate", "operator": ">=", "value": 0.9}]},
    })
    app = Experiment(spec, CONFIG.parent, registry=registry)
    pool = app.planner.space()
    seeds = search.seeds(pool, spec.matrix)
    assert [item.candidate_id for item in search.seeds(tuple(reversed(pool)), spec.matrix)] == [
        item.candidate_id for item in seeds
    ]
    assert len(seeds) == len({niche(item.proposal.parameters) for item in seeds}) == 9
    assert all(item.supported and item.proposal.parameters["threads"] in (4, 16) for item in seeds)

    directory, feedback, recommendation = app.run()
    assert len(received) == len(expected_batches) and len(feedback.trials) == 9 + sum(expected_batches)
    assert recommendation.selected_candidate_id
    baseline = {item.candidate_id for item in seeds}
    assert json.loads((directory / "round0_selection.json").read_text()) == [
        item.candidate_id for item in seeds
    ]
    trials = {item.candidate_id: item for item in feedback.trials}
    seen = set(baseline)
    previous = []
    for index, expected in enumerate(expected_batches, 1):
        record = json.loads((directory / f"advisor_rounds/{index:02d}.json").read_text())
        proposals = record["proposals"]
        anchors = record["advisor_anchors"]
        assert record["feedback"]["previous_round_candidate_ids"] == previous
        assert len(record["feedback"]["test_history"]["rows"]) == len(seen)
        assert len(anchors) == 2 and proposals[:2] == anchors
        ids = [f"c-{fingerprint(item['parameters'])}" for item in proposals]
        assert len(ids) == len(set(ids)) == expected and seen.isdisjoint(ids)
        assert all(item["parent_candidate_id"] in ids[:2] for item in proposals[2:])
        if expected == 9:
            assert len({niche(item["parameters"]) for item in proposals}) == 9
        assert all(trials[cid].diagnostics["repeats"] == 3 for cid in ids)
        previous = ids
        seen.update(ids)
    assert len({niche(item["parameters"]) for item in
                json.loads((directory / "analysis/map_elites.json").read_text())}) == 9
    stop = json.loads((directory / "analysis/feedback_stop.json").read_text())
    assert stop["stop_reason"] == "no_legal_candidates"
    runs = Counter(p.read_bytes() for p in (directory / "runs").glob("*/manifest.json"))
    app.run()
    assert len(received) == len(expected_batches)
    assert runs == Counter(p.read_bytes() for p in (directory / "runs").glob("*/manifest.json"))
