import json
from pathlib import Path

import pytest

from edgellm.analysis.energy import integrate_power
from edgellm.analysis.recommend import PACKAGE_ENERGY, rank_trials, recommend, weighted_scores
from edgellm.analysis.speculative_trace import draft_snapshots, window_summary
from edgellm.core.planner import fingerprint
from edgellm.core.schema import Candidate, CandidateProposal, ExperimentSpec, FeedbackSummary, ResearchGoal, TrialSummary
from edgellm.experiment import Experiment
from edgellm.explorer.guided import LLMGuidedSearch
from edgellm.explorer.local_advisor import ParameterReply
from edgellm.explorer.map_elites import MapElitesAdvisor, MapElitesSettings
from edgellm.explorer.search import fit_ranked_prompt


def _goal():
    return ResearchGoal.model_validate({
        "objectives": [{"metric": "overall_pass_rate", "direction": "max"},
                       {"metric": "tpot_ms", "direction": "min"}],
        "tpot_tie_ms": 0.1,
    })


def _trial(name, quality, tpot, energy=None):
    metrics = {"overall_pass_rate": quality, "tpot_ms": tpot}
    signatures = {}
    if energy is not None:
        metrics[PACKAGE_ENERGY] = energy
        signatures[PACKAGE_ENERGY] = ("J/100 tokens", "request", "apu_package", "sensor")
    return TrialSummary(candidate_id=name, parameters={}, status="COMPLETED", simulated=False,
                        metrics=metrics, metric_signatures=signatures)


def test_quality_and_tpot_bands_take_priority_over_energy():
    best_tpot = _trial("fast", 0.8, 7.0, 5)
    close = _trial("efficient", 0.8, 7.05, 4)
    outside = _trial("outside", 0.8, 7.12, 1)
    low_quality = _trial("low-quality", 0.7, 2, 0.1)
    trials = [outside, close, low_quality, best_tpot]
    assert [row.candidate_id for row in rank_trials(trials, _goal())] == [
        "efficient", "fast", "outside", "low-quality",
    ]
    assert rank_trials([best_tpot, _trial("missing", 0.8, 7.05)], _goal())[0] == best_tpot


def test_weighted_ranking_enforces_quality_gate_and_selects_highest_score():
    goal = ResearchGoal.model_validate({
        "objectives": [{"metric": "overall_pass_rate", "direction": "max"},
                       {"metric": "tpot_ms", "direction": "min"}],
        "constraints": [{"metric": "overall_pass_rate", "operator": ">=", "value": 0.70}],
        "weighted_ranking": {},
    })
    signatures = {
        "overall_pass_rate": ("ratio", "dataset", "quality", "fixture"),
        "tpot_ms": ("ms/token", "request", "inference", "fixture"),
        "ttft_ms": ("ms", "request", "inference", "fixture"),
    }
    entries = [
        _trial("quality", 31 / 39, 17.29, 163.38),
        _trial("tradeoff", 30 / 39, 11.69, 99.58),
        _trial("below-gate", 0.699, 0.1, 1),
    ]
    trials = tuple(row.model_copy(update={"partition": "fixture", "metrics": {**row.metrics, "ttft_ms": 100},
                                         "metric_signatures": {**row.metric_signatures, **signatures}})
                   for row in entries)
    assert rank_trials(trials, goal)[0].candidate_id == "below-gate"
    winner = recommend(trials, goal, simulated=False)
    assert winner.selected_candidate_id == "tradeoff"
    assert winner.weighted_score == pytest.approx(75.143, abs=0.001)

    missing = trials[0].model_copy(update={
        "candidate_id": "missing", "metrics": {key: value for key, value in trials[0].metrics.items()
                                               if key != PACKAGE_ENERGY},
    })
    scores = weighted_scores([trials[0], missing], goal.weighted_ranking)
    assert scores["quality"] == scores["missing"]
    faster_first_token = trials[0].model_copy(update={
        "candidate_id": "fast-ttft", "metrics": {**trials[0].metrics, "ttft_ms": 50},
    })
    scores = weighted_scores([trials[0], faster_first_token], goal.weighted_ranking)
    assert scores["fast-ttft"] - scores["quality"] == pytest.approx(0.5)
    with pytest.raises(ValueError, match="pass_rate_weight"):
        type(goal.weighted_ranking)(pass_rate_weight=0.65, tpot_weight=0.25, energy_weight=0.05)


def test_ranked_prompt_preserves_full_and_reserves_three_overflow_groups():
    ids = [f"candidate-{i:02}" for i in range(30)]
    def payload():
        return {"measured_candidates": [{"candidate_id": cid, "detail": "x" * 110} for cid in ids],
                "test_history": {"rows": [[i] for i in range(len(ids))]}, "allowed_axes": {"threads": [4, 8]}}

    budget = {}
    prompt = fit_ranked_prompt("Instruction", payload(), len, 10000, budget, ranked=ids, recent=ids)
    assert json.loads(prompt.split("\n", 1)[1]) == payload() and budget["mode"] == "full"
    prompt = fit_ranked_prompt("Instruction", payload(), len, 1600, budget, ranked=ids, recent=ids[10:] + ids[:10])
    body = json.loads(prompt.split("\n", 1)[1])
    groups = budget["groups"]
    assert all(group["candidate_ids"] for group in groups.values())
    selected = [cid for group in groups.values() for cid in group["candidate_ids"]]
    assert len(selected) == len(set(selected)) < len(ids)
    assert set(selected) == {item["candidate_id"] for item in body["measured_candidates"]}
    assert len(prompt) <= 1600 and body["allowed_axes"] == {"threads": [4, 8]}
    assert groups["best"]["candidate_ids"][0] == ids[0]
    assert groups["worst"]["candidate_ids"][0] == ids[-1]


def test_actual_config_seed_sampling_covers_five_corners_and_four_centers():
    config = Path("configs/experiments/feedback_10_formal.yaml").resolve()
    spec = ExperimentSpec.from_file(config)
    app = Experiment(spec, config.parent)
    policy = MapElitesAdvisor(MapElitesSettings.model_validate(spec.search.settings), config.parent)
    pool = app.planner.space()
    selection = policy.seed_strata(pool, spec.matrix)
    assert selection == policy.seed_strata(reversed(pool), spec.matrix)
    assert sum(record["region"] == "corner" for _, record in selection) == 5
    assert sum(record["region"] == "center" for _, record in selection) == 4
    assert len({(candidate.proposal.parameters["quantization"], candidate.proposal.parameters["decoding"])
                for candidate, _ in selection}) == 9
    assert all(candidate.supported for candidate, _ in selection)


def test_power_integration_clips_to_the_request_and_requires_coverage():
    samples = [(0, 20), (100_000_000, 20), (200_000_000, 20), (300_000_000, 20)]
    assert integrate_power(samples, 50_000_000, 250_000_000, 110_000_000) == (4, 20)
    assert integrate_power(samples, 50_000_000, 250_000_000, 95_000_000) is None
    assert integrate_power(samples, 50_000_000, 400_000_000, 110_000_000) is None


def test_native_log_deltas_and_parallel_trace_windows():
    lines = [
        "statistics ngram-simple: #calls(b,g,a) = 1 198 56, #gen drafts = 56, #acc drafts = 56, "
        "#gen tokens = 223, #acc tokens = 56, dur(b,g,a) = 0.000, 0.098, 0.003 ms",
        "statistics ngram-simple: #calls(b,g,a) = 2 396 112, #gen drafts = 112, #acc drafts = 112, "
        "#gen tokens = 446, #acc tokens = 112, dur(b,g,a) = 0.000, 0.192, 0.004 ms",
    ]
    first, second = draft_snapshots(lines, "ngram-simple")
    assert first["delta"]["tokens_generated"] == second["delta"]["tokens_generated"] == 223
    assert second["delta"]["draft_generation_ms"] == 0.094
    assert window_summary([(0, 6_000_000), (4_000_000, 9_000_000)], 1_000_000, 8_000_000) == {
        "count": 2, "duration_sum_ms": 9, "union_ms": 7,
    }


def test_duplicate_proposal_returns_measured_evidence_to_advisor(tmp_path, monkeypatch):
    config = Path("configs/experiments/feedback_10_formal.yaml").resolve()
    spec = ExperimentSpec.from_file(config)
    policy = LLMGuidedSearch(MapElitesSettings.model_validate(spec.search.settings), config.parent)
    params = [{"threads": threads, "backend": "rocm", "quantization": "Q4_K_M"} for threads in (4, 8, 16)]
    key = lambda p: "c-" + fingerprint(p)
    metrics = {"overall_pass_rate": 0.8, "tpot_ms": 7.0, PACKAGE_ENERGY: 10}
    parents = tuple(TrialSummary(
        candidate_id=key(p), parameters=p, status="COMPLETED", metrics=metrics, simulated=True,
        diagnostics={"evidence_run_ids": ["trace-real"]}, run_ids=["speed-real"],
    ) for p in params[:2])
    remaining = Candidate(candidate_id=key(params[2]), supported=True, proposal=CandidateProposal(
        proposal_id="p-" + fingerprint(params[2]), parameters=params[2],
    ))
    requests = []

    def propose(render, log, *, response_model):
        request = json.loads(render(len, 100000).split("\n", 1)[1])
        requests.append(request)
        if len(requests) == 2:
            evidence, = request["duplicate_results"]
            assert evidence["candidate_id"] == parents[1].candidate_id
            assert evidence["metrics"] == metrics
            assert evidence["diagnostics"]["evidence_run_ids"] == ["trace-real"]
        return ParameterReply.model_validate({
            "observations": ["Measured parent candidates"], "bottleneck_hypotheses": ["Thread scaling"],
            "conclusions": ["Measure another thread count"], "uncertainties": ["Scaling is unverified"],
            "proposals": [{
            "parent": "parent-1", "changes": {"threads": 8 if len(requests) == 1 else 16},
            "rationale": "Compare thread counts", "expected_impact": "Lower TPOT",
            "validation_focus": "Compare TPOT at the same pass rate",
        }]})

    monkeypatch.setattr(policy.advisor, "propose", propose)
    record, proposals = policy.propose_round(
        _goal(), FeedbackSummary(experiment_id="fixture", trials=parents), (remaining,),
        {"threads": (4, 8, 16)}, 1, 1, tmp_path / "proposal.log",
        previous_round_ids=(), candidate_rounds=dict.fromkeys((p.candidate_id for p in parents), 0),
    )
    assert len(proposals) == 1 and proposals[0].parameters["threads"] == 16
    assert record["retry_attempts"] == 1 and not record["retry_exhausted"]
    assert record["proposal_events"][0]["reason"] == "already_measured"
