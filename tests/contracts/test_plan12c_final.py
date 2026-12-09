import hashlib
import json

import pytest

from edgellm.analysis.feedback_evidence import decision_summary, exposed_summary, resolve_evidence
from edgellm.analysis.recommend import rank_feasible
from edgellm.core.schema import ResearchGoal, TrialSummary
from edgellm.explorer.local_advisor import EvidenceParameterChangeV2, EvidenceParameterReply


def trial(cid, pass_rate, tpot, *, energy=None, method="speed", status="COMPLETED"):
    metrics = {"overall_pass_rate":pass_rate,"tpot_ms":tpot,"ttft_ms":100}
    signatures={name:("unit","request","domain",method) for name in metrics}
    if energy is not None:
        metrics["package_j_per_100_tokens"]=energy
        signatures["package_j_per_100_tokens"]=("J","request","package",method)
    return TrialSummary(candidate_id=cid,parameters={"threads":4},status=status,simulated=False,
                        partition="shared-protocol",metrics=metrics,metric_signatures=signatures)


def test_summary_uses_existing_feasible_ranking_and_labels_omitted_leaders():
    goal=ResearchGoal.model_validate({"objectives":[{"metric":"overall_pass_rate","direction":"max"},
        {"metric":"tpot_ms","direction":"min"}],"constraints":[
        {"metric":"overall_pass_rate","operator":">=","value":.45}],
        "weighted_ranking":{}})
    history=[trial("fast",.25,3,energy=10),trial("a",.75,8),trial("b",.75,8,energy=20),
             trial("failed",1,1,status="FAILED")]
    tags={row.candidate_id:f"parent-{i}" for i,row in enumerate(history,1)}
    summary=decision_summary(history,goal,tags)
    assert [r["candidate_id"] for r in summary["ranking"]]==[r.candidate_id for r in rank_feasible(history,goal)]
    assert summary["objective_leader_and_current_incumbent"]["candidate_id"]=="a"
    assert not summary["weighted_energy_included"]
    global_fast=summary["leaders_by_metric"]["completed_by_comparable_group"]["tpot_ms"][0]
    assert global_fast["candidate_id"]=="fast"
    assert summary["leaders_by_metric"]["feasible_by_comparable_group"]["tpot_ms"][0]["tied"]==2
    removed=exposed_summary(summary,{"a"})
    leader=removed["leaders_by_metric"]["completed_by_comparable_group"]["tpot_ms"][0]
    assert leader["candidate_id"]=="fast" and not leader["detail_submitted"]
    assert "parent" not in leader and "evidence_id" not in leader
    split=decision_summary(history+[trial("other",.5,4,method="mixed")],goal,{**tags,"other":"parent-5"})
    assert len(split["leaders_by_metric"]["completed_by_comparable_group"]["tpot_ms"])==2
    assert not split["ranking"]


@pytest.mark.parametrize("kind,reason",[
    ("ok",None),("other_parent","wrong_parent_evidence"),
    ("unknown","unknown_or_omitted_evidence"),("trim","parent_evidence_not_submitted"),
    ("branch","evidence_scope_mismatch"),("hash","stale_f0"),("missing","unavailable_evidence"),
])
def test_id_only_resolves_actual_fitted_scoped_value(kind,reason):
    scope={"branch":"llm_guided_search","round":1,"attempt":0,"experiment_id":"fresh"}
    row={"candidate_id":"candidate-1","parent":"parent-1","evidence":{"parent-1/gpu1.sum_ms":
          {"value":None if kind=="missing" else 1983.237352,"unit":"ms","scope":"capture","source":"run/raw"}}}
    fitted={"evidence_scope":scope if kind!="branch" else {**scope,"branch":"heuristic_local_search"},
            "measured_candidates":[] if kind=="trim" else [row]}
    proposal=EvidenceParameterChangeV2.model_validate({"parent":"parent-1","changes":{"threads":8},
        "evidence_refs":[{"evidence_id":{"other_parent":"parent-2/gpu1.sum_ms",
                                        "unknown":"parent-1/gpu1.count"}.get(kind,"parent-1/gpu1.sum_ms")}],
        "rationale":"The observed capture motivates a bounded test.","expected_impact":"Hypothesis: lower TPOT",
        "validation_focus":"Repeat TPOT and quality"})
    digest=hashlib.sha256(json.dumps(fitted,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    error,resolved=resolve_evidence(proposal,fitted,submitted_hash="actual",f0_hash=digest if kind!="hash" else "stale",
                                    scope=scope,known_parents={"parent-1":"candidate-1"})
    assert error==reason
    if reason is None:
        assert resolved[0]["value"]==1983.237352 and resolved[0]["source"]=="run/raw"
        assert resolved[0]["request_sha256"]=="actual"
    else:
        assert resolved==[]


def test_v1_historical_reply_retains_numeric_reference():
    reply=EvidenceParameterReply.model_validate({
        "observations":["Recorded TPOT"],"bottleneck_hypotheses":["Scope limited"],
        "conclusions":["Test"],"uncertainties":["Unverified effect"],"proposals":[{
            "parent":"parent-1","changes":{"threads":8},"rationale":"Test","expected_impact":"Lower TPOT",
            "validation_focus":"Clean protocol","evidence_refs":[
                {"evidence_id":"parent-1/tpot_ms","value":8.35,"unit":"ms/token"}]}]})
    assert reply.proposals[0].evidence_refs[0].value==8.35
