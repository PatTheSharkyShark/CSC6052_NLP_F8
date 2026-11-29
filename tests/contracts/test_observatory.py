import json
from types import SimpleNamespace

import pytest

from edgellm.core import runner
from edgellm.core.schema import InferenceOutput, RunSpec, TaskSample
from edgellm.core.schema import WeightedRanking
from edgellm.dashboard.decision import project_decisions, score_components
from edgellm.dashboard.evidence import coverage_ledger
from edgellm.dashboard.export import _f0
from edgellm.dashboard.impact import project_impact
from edgellm.dashboard.round_graph import project_graph
from edgellm.dashboard.timeline import timeline_window
from edgellm.sustained import summarize_run
from edgellm.storage.artifacts import ResultStore


def test_round_graph_uses_submitted_feedback_and_keeps_rejected_duplicates():
    rounds = {
        0: {"source": "seed.json", "state": "baseline", "incumbent_source": "seed.json"},
        1: {
            "source": "round.json", "state": "recorded", "incumbent_source": "stop.json",
            "decision": {
                "feedback": {"measured_candidates": [{"candidate_id": "seed"}]},
                "requests": [{"feedback": {"measured_candidates": []}}],
                "proposal_events": [{"candidate_id": "seed", "reason": "already_measured"}],
            },
        },
    }
    branches = {"llm": {
        "candidates": {"seed": {"round": 0, "status": "COMPLETED", "source": "seed.json"}},
        "rounds": rounds, "final": {}, "final_source": None,
    }}
    graph = project_graph(branches, {"seed"})
    assert {edge["relation"] for edge in graph["edges"]} == {"round_next", "proposal_output", "duplicate_of"}
    assert graph["nodes"]["proposal:llm:1:0"]["state"] == "rejected"
    rounds[1]["decision"]["requests"][0]["feedback"]["measured_candidates"].append({"candidate_id": "seed"})
    graph = project_graph(branches, {"seed"})
    assert any(edge["relation"] == "feedback_input" for edge in graph["edges"])


def test_round_graph_orders_baseline_before_recorded_decisions():
    rounds = {number: {"source": f"{number}.json", "state": "recorded", "incumbent_source": None}
              for number in (1, 3, 0)}
    branches = {"llm": {"candidates": {}, "rounds": rounds, "final": {}, "final_source": None}}
    graph = project_graph(branches, set())
    transitions = [(edge["from"], edge["to"]) for edge in graph["edges"] if edge["relation"] == "round_next"]
    assert transitions == [("round:llm:0", "round:llm:1"), ("round:llm:1", "round:llm:3")]


def test_decision_components_require_a_reconcilable_archived_total():
    weights = WeightedRanking()
    metrics = {"overall_pass_rate": 0.8, "tpot_ms": 10, "ttft_ms": 100, "package_j_per_100_tokens": 60}
    components = score_components(79.25, metrics, weights)
    assert components["overall_pass_rate"]["points"] == pytest.approx(56)
    assert components["package_j_per_100_tokens"]["points"] == pytest.approx(8)
    without_energy = score_components(71.25 / 0.9, metrics, weights)
    assert without_energy["package_j_per_100_tokens"] == {"weight": 0, "points": 0}
    assert score_components(None, metrics, weights) is None
    assert score_components(50, metrics, weights) is None


def test_decision_projection_keeps_scores_branch_local_and_matches_exact_reply():
    suggestion = {"parent": "parent-1", "rationale": "verbatim", "changes": {"threads": 8}}
    decision = {"requests": [{}, {"reply": {"proposals": [suggestion]}}],
                "proposal_events": [{**suggestion, "source": "llm_guided_search"}],
                "feedback": {"measured_candidates": [{"candidate_id": "c-a", "weighted_score": 75.0},
                                                      {"candidate_id": "c-b"}]}}
    branch = {"candidates": {"c-a": {}, "c-b": {}}, "final": {}, "final_source": None,
              "rounds": {1: {"decision": decision, "source": "01.json", "trajectory": {}, "incumbent_source": None}}}
    basic = {**branch, "rounds": {}}
    result = project_decisions({"llm": branch, "basic": basic}, WeightedRanking())
    assert result["llm"]["reply_attempts"] == {1: {0: 1}}
    assert result["llm"]["scores"]["c-a"][0]["total"] == 75.0
    assert "c-b" not in result["llm"]["scores"]
    assert not result["basic"]["scores"]


def test_window_keeps_unverified_clock_local_and_counts_overlap(tmp_path):
    native = tmp_path / "traces/native"
    native.mkdir(parents=True)
    (tmp_path / "manifest.json").write_text(json.dumps({"run_id": "r-test", "spec": {"profile": "deep_profile"}}))
    (native / "a_kernel_trace.csv").write_text(
        "Start_Timestamp,End_Timestamp,Kernel_Name,Correlation_Id\n"
        "100000000,104000000,gemm,1\n"
        "102000000,106000000,gemm,2\n"
    )
    footprint = timeline_window(tmp_path, {"clock": "foreign"}, str, duration_ms=5)
    lane = footprint["lanes"][0]
    assert not lane["aligned"]
    assert lane["stats"] == {"count": 2, "duration_sum_ms": 7, "union_ms": 5}
    assert lane["events"][1]["line"] == 3
    assert footprint["capture_stats"][0]["stats"] == {"count": 2, "duration_sum_ms": 8, "union_ms": 6}
    assert footprint["overlap"]["hip_gpu_union_overlap_ms"] is None
    family = footprint["families"]["Matrix multiply (a_kernel_trace.csv)"]
    assert family["complete_events"] == 1
    assert family["median_duration_us"] == 4000
    assert family["median_start_gap_us"] is None


def test_overlap_only_uses_verified_clock_lanes_and_counts_cpu_points(tmp_path):
    native = tmp_path / "traces/native"
    native.mkdir(parents=True)
    (tmp_path / "manifest.json").write_text(json.dumps({"run_id": "r-test", "spec": {"profile": "deep_profile"}}))
    stamps = [("REQUEST_START", 100_000_000), ("REQUEST_END", 106_000_000)]
    (tmp_path / "events.jsonl").write_text("\n".join(
        json.dumps({"clock": "monotonic", "sample_id": "req", "event": name, "timestamp_ns": ns})
        for name, ns in stamps
    ))
    (native / "a_kernel_trace.csv").write_text("Start_Timestamp,End_Timestamp,Kernel_Name\n101000000,104000000,gemm\n")
    (native / "a_hip_api_trace.csv").write_text("Start_Timestamp,End_Timestamp,Function\n102000000,106000000,launch\n")
    (native / "collector.json").write_text('{"sample_clock":"monotonic"}')
    (native / "perf_samples.txt").write_text(
        "llama-server 1/1 0.100000000:\nllama-server 1/1 0.103000000:\nllama-server 1/1 0.104000000:\n"
    )
    receipt = {"clock": "monotonic", "rocprof_clock": "monotonic", "rocprof_windows": {"kernel": {}, "hip_api": {}}}
    footprint = timeline_window(tmp_path, receipt, str, duration_ms=5)
    assert footprint["overlap"] == {"hip_gpu_union_overlap_ms": 2, "cpu_samples_on_active_gpu": 1, "cpu_samples": 3}
    del receipt["rocprof_windows"]["hip_api"]
    assert timeline_window(tmp_path, receipt, str, duration_ms=5)["overlap"]["hip_gpu_union_overlap_ms"] is None
    del receipt["rocprof_clock"]
    footprint = timeline_window(tmp_path, receipt, str, duration_ms=5)
    assert footprint["overlap"]["cpu_samples_on_active_gpu"] is None
    assert footprint["capture_overlaps"][0]["hip_gpu_union_overlap_ms"] == 2
    assert footprint["lanes"][0]["events"][0]["request"] is None


def test_feedback_filters_only_held_out_records():
    value = {"held_out": {"secret": 1}, "history": [{"split": "held_out"}, {"split": "development"}]}
    assert _f0(value) == {"history": [{"split": "development"}]}


def test_collector_coverage_distinguishes_receipt_status_from_numeric_evidence():
    run = {"id": "r-a", "profile": "deep_profile", "status": "COMPLETED", "simulation": False,
           "receipts": {"cpu_trace": {"availability": "UNAVAILABLE", "reason": "GPU only", "source": "collector.json"}}}
    candidate = {"metrics": {"package_energy_j": None},
                 "diagnostics": {"features": [{"signal": "perf_page_faults", "median": 0}]}}
    ledger = coverage_ledger({"llm": {"runs": {"a": run}, "candidates": {"a": candidate}}})["llm"]
    assert ledger["collectors"][0]["availability"] == "UNAVAILABLE"
    assert ledger["collectors"][0]["receipts"] == [{"run": "r-a", "source": "collector.json"}]
    assert ledger["measured_candidate_counts"] == {"perf_page_faults": 1}


def test_impact_uses_matching_clean_records_and_omits_uncalibrated_stages(tmp_path):
    def record(candidate, batch, tpot):
        return {
            "directory": "llm/archive", "policy": "llm", "candidate_id": candidate,
            "parameters": {"batch": batch, "kv": "q8"}, "status": "COMPLETED",
            "partition": "same-protocol", "run_ids": ["r-" + candidate], "quality": {},
            "metrics": {"tpot_ms": tpot}, "metric_signatures": {"tpot_ms": "same-workload"},
            "diagnostics": {"requests": [{"clock": "monotonic", "rocprof_windows": {"kernel": {}}}]},
        }

    before, after = record("a", 256, 6), record("b", 512, 5)
    pair = {"id": "batch-001", "configurations": ["llm/a", "llm/b"], "from": 256, "to": 512,
            "delta": {"tpot_ms": -1}, "repeat_tpot_stdev": [0.1, 0.2],
            "stage_from": {"kernel_post_first_token_union_ms": 5, "http_draft_n": 10},
            "stage_to": {"kernel_post_first_token_union_ms": 4, "http_draft_n": 12}}
    runs = {f"r-{cid}": {"candidate": cid, "profile": "benchmark", "status": "COMPLETED", "simulation": False}
            for cid in ("a", "b")}
    branches = {"llm": {"directory": str(tmp_path / "llm/archive"), "runs": runs,
                        "candidates": {row["candidate_id"]: {**row, "signatures": row["metric_signatures"]}
                                       for row in (before, after)}}}
    source = tmp_path / "configuration_impact_evidence.json"
    raw = {"records": {"llm/a": before, "llm/b": after}, "pairs": {"batch": [pair]}}
    source.write_text(json.dumps(raw))
    report = project_impact(tmp_path, branches, set(), str)
    result, = report["pairs"]["batch"]
    assert result["stages"] == {"http_draft_n": [10, 12]}
    assert result["unverified_stages"] == ["kernel_post_first_token_union_ms"]
    assert report["endpoints"]["llm/a"]["run_groups"]["Clean benchmark"] == ["r-a"]
    pair["delta"]["tpot_ms"] = -3
    source.write_text(json.dumps(raw))
    assert project_impact(tmp_path, branches, set(), str)["unavailable_pairs"] == {"batch": 1}


def test_sustained_windows_use_completed_requests_and_actual_tokens(tmp_path):
    second = 1_000_000_000
    events = [
        {"event": "SUSTAINED_START", "payload": {"start_ns": 10 * second, "deadline_ns": 130 * second}},
        {"event": "REQUEST_END", "sample_id": "a", "timestamp_ns": 11 * second},
        {"event": "REQUEST_END", "sample_id": "b", "timestamp_ns": 70 * second},
        {"event": "REQUEST_END", "sample_id": "c", "timestamp_ns": 131 * second},
        {"event": "SUSTAINED_END", "timestamp_ns": 131 * second},
    ]
    outputs = [
        {"sample_id": key, "native": {"usage": {"completion_tokens": tokens},
                                     "timings": {"predicted_ms": elapsed, "predicted_n": native_tokens}}}
        for key, tokens, elapsed, native_tokens in (("a", 10, 50, 10), ("b", 12, 70, 9), ("c", 14, 70, 14))
    ]
    telemetry = [{"clock": "monotonic", "timestamp_ns": 20 * second, "name": "package_power",
                  "domain": "apu_package", "unit": "W", "value": 15}]
    for name, rows in (("events", events), ("outputs", outputs), ("telemetry", telemetry)):
        (tmp_path / f"{name}.jsonl").write_text("\n".join(json.dumps(row) for row in rows))
    result = summarize_run(tmp_path, SimpleNamespace(status="COMPLETED", run_id="r-test"))
    first, second_window = result["windows"]
    assert result["overrun_s"] == 1
    assert first["tpot_ms"] == 5 and first["completion_tps"] == 10 / 60
    assert first["telemetry"][0]["domain"] == "apu_package"
    assert second_window["output_tokens"] == 12 and second_window["tpot_ms"] is None
    with pytest.raises(ValueError, match="completed sustained interval"):
        summarize_run(tmp_path, SimpleNamespace(status="INTERRUPTED", run_id="r-test"))


def test_sustained_runner_schedule_with_fixture_clock_and_runtime(tmp_path, monkeypatch):
    # Exercise the scheduling and artifact path with no model or device I/O.
    now = 0
    responses = []
    monkeypatch.setattr(runner, "time", SimpleNamespace(monotonic_ns=lambda: now))
    monkeypatch.setattr(runner, "hardware_info", lambda: {})

    def reply(sample, emit):
        nonlocal now
        now += 400_000_000
        responses.append(sample.sample_id)
        assert not sample.reference
        return InferenceOutput(sample_id=sample.sample_id, text="fixture")

    runtime = SimpleNamespace(load_candidate=lambda *_: {"simulated": True}, infer=reply, unload=lambda: None)
    request = TaskSample(sample_id="speed", source={}, input={}, reference={"held-out": "unused"})
    spec = RunSpec(experiment_id="fixture", candidate_id="fixture", profile="sustained", collectors=(),
                   contributes_to_comparison=False, repeat=0, warmups=1, parameters={})
    store = ResultStore(tmp_path, "fixture")
    run = runner.execute_run(spec, store, None, (request,), runtime, {}, simulated=True, request_duration_s=1)
    assert run.status == "COMPLETED"
    assert responses == ["speed", "speed.repeat-0", "speed.repeat-1", "speed.repeat-2"]
    path = store.runs_dir / run.run_id
    report = summarize_run(path, run)
    assert report["overrun_s"] == 0.2
    assert report["windows"][0]["requests"] == 2
    assert report["windows"][0]["output_tokens"] is None

    responses.clear()
    ordinary = spec.model_copy(update={"profile": "benchmark", "contributes_to_comparison": True})
    with pytest.raises(ValueError, match="requires positive duration"):
        runner.execute_run(ordinary, store, None, (request,), runtime, {}, simulated=True, request_duration_s=1)
    run = runner.execute_run(ordinary, store, None, (request,), runtime, {}, simulated=True)
    assert run.status == "COMPLETED" and responses == ["speed", "speed"]
