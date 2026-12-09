from types import SimpleNamespace

import pytest

from edgellm.analysis.dispatch import capture_dispatch_evidence
from edgellm.analysis.feedback_evidence import evidence_error, single_axis_pairs
from edgellm.analysis.resources import perf_interval_summary
from edgellm.core.planner import fingerprint
from edgellm.core.schema import TrialSummary
from edgellm.explorer.local_advisor import EvidenceReference


def test_gpu_capture_rejects_invalid_and_keeps_devices_separate(tmp_path):
    path = tmp_path / "kernel.csv"
    path.write_text(
        "Agent_Id,Kernel_Name,Start_Timestamp,End_Timestamp\n"
        "A,softmax,0,4000\nA,gemm,2000,6000\nA,invalid,7000,6000\nB,gemm,2000,6000\n"
    )
    left, right = capture_dispatch_evidence(path)
    assert left["count"] == 2 and right["count"] == 1
    assert left["sum_ms"] == .008 and left["active_union_ms"] == .006
    assert left["duration_us"]["p99"] == 4
    assert left["rejected_rows_in_file"] == 1 and left["phase_unknown_events"] == 2
    assert left["active_ratio"] is None and left["decode_dispatches_per_token"] is None
    assert "Other or fused" in left["families"]


def test_cpu_uses_matched_intervals_and_separate_service_denominator(tmp_path):
    path = tmp_path / "perf.csv"
    rows = []
    for seconds, running in ((.1, 100), (.2, 100), (.3, 50), (.4, 100)):
        rows.extend([
            f"{seconds},2000000,,instructions,1000,{running}",
            f"{seconds},1000000,,cycles,1000,{running}",
            f"{seconds},200,msec,task-clock,1000,100",
        ])
    path.write_text("\n".join(rows))
    summary = perf_interval_summary(path)
    assert summary["ipc"] == 2 and summary["matched_pmu_intervals"] == 1
    assert summary["task_clock_intervals"] == 2
    assert summary["delivered_core_equivalents"] == pytest.approx(2)
    path.write_text("")
    assert perf_interval_summary(path)["ipc"] is None


def test_pair_requires_single_axis_and_matching_partition_and_signature():
    def trial(threads, tp, partition="same", method="method"):
        params = {"threads": threads, "backend": "rocm"}
        return TrialSummary(candidate_id="c-"+fingerprint(params), parameters=params,
                            status="COMPLETED", simulated=False, partition=partition,
                            metrics={"tpot_ms": tp}, metric_signatures={"tpot_ms": ("ms/token","request","decode",method)})
    rows = (trial(4, 10), trial(8, 8), trial(16, 9, "other"), trial(12, 7, method="new"))
    tags = {item.candidate_id: f"parent-{i}" for i, item in enumerate(rows, 1)}
    pair, = single_axis_pairs(rows, tags)
    assert pair["parents"] == ["parent-1", "parent-2"]
    assert pair["metrics"]["tpot_ms"] == {"parent": 10, "child": 8, "delta": -2,
                                        "relative_delta": -.2, "unit": "ms/token"}


@pytest.mark.parametrize(("evidence_id", "value", "unit", "expected"), (
    ("parent-1/gpu1.sum_ms", 10, "ms", None),
    ("parent-2/gpu1.sum_ms", 10, "ms", "unknown_or_wrong_parent_evidence"),
    ("parent-1/gpu1.sum_ms", 10, "s", "evidence_unit_mismatch"),
    ("parent-1/gpu1.sum_ms", 8, "ms", "evidence_value_mismatch"),
))
def test_submitted_parent_evidence_exact_value_and_units(evidence_id, value, unit, expected):
    suggestion = SimpleNamespace(parent="parent-1",
                                 evidence_refs=[EvidenceReference(evidence_id=evidence_id, value=value, unit=unit)])
    payload = {"measured_candidates": [{"parent": "parent-1", "evidence": {
        "parent-1/gpu1.sum_ms": {"value": 10, "unit": "ms"}}}]}
    assert evidence_error(suggestion, payload) == expected


def test_pair_records_are_trimmed_with_both_parent_rows():
    import json
    from edgellm.explorer.search import fit_ranked_prompt

    ids = [f"candidate-{i}" for i in range(20)]
    payload = {
        "measured_candidates": [{"candidate_id": cid, "parent": f"parent-{i}", "detail": "x"*120}
                                for i,cid in enumerate(ids)],
        "test_history": {"rows": [[i] for i in range(len(ids))]},
        "pair_evidence": [{"candidate_ids": [left, right]} for left,right in zip(ids, ids[1:])],
        "measured_single_axis_changes": {f"parent-{i}": {"threads": [8]} for i in range(len(ids))},
    }
    budget = {}
    prompt = fit_ranked_prompt("Instruction", payload, len, 2100, budget, ranked=ids, recent=ids)
    result = json.loads(prompt.split("\n", 1)[1])
    selected = {row["candidate_id"] for row in result["measured_candidates"]}
    assert budget["mode"] == "ranked" and selected < set(ids)
    assert all(set(pair["candidate_ids"]) <= selected for pair in result["pair_evidence"])
    assert set(result["measured_single_axis_changes"]) == {row["parent"] for row in result["measured_candidates"]}
