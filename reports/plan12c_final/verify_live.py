"""Validate the v2 decision, shared baseline, and subsequent real measurements."""
import hashlib
import json
from datetime import datetime
from pathlib import Path

from edgellm.analysis.feedback_evidence import decision_summary, resolve_evidence
from edgellm.core.schema import ExperimentSpec, FeedbackSummary
from edgellm.explorer.local_advisor import EvidenceParameterReplyV2

def read(path):
    return json.loads(path.read_text())

def digest(data):
    return hashlib.sha256(data).hexdigest()

root = Path("results/amd_feedback_12c_final_smoke_v1")
report = read(root / "comparison.json")
snapshot = read(root / "round0_snapshot.json")
assert snapshot["legal_pool_size"] == 1728 and len(snapshot["seed_ids"]) == 9
assert set(report["policies"]) == {"llm_guided_search","heuristic_local_search"}
spec = ExperimentSpec.from_file(Path("configs/experiments/feedback_12c_final_smoke.yaml"))
for policy,outcome in report["policies"].items():
    branch=root/policy/root.name
    assert len(outcome["trajectory"])==2 and 0 < outcome["followups_evaluated"] <= 9
    assert outcome["final"]["status"]=="VALIDATED"
    manifests={p.parent.name:read(p) for p in branch.glob("runs/*/manifest.json")}
    for run, files in snapshot["raw_runs"].items():
        for filename, signature in files.items():
            assert digest((branch/"runs"/run/filename).read_bytes())==signature
    for run_id in outcome["final"]["confirmation_run_ids"]:
        assert not manifests[run_id]["simulated"] and manifests[run_id]["status"]=="COMPLETED"
    path=branch/"advisor_rounds/01.json"
    record=read(path)
    decision_time=datetime.fromisoformat(record["decided_at"])
    for event in record["proposal_events"]:
        if event["accepted"]:
            receipts=[m["run_id"] for m in manifests.values() if m["spec"]["candidate_id"]==event["candidate_id"]
                      and m["spec"]["profile"]=="benchmark" and m["status"]=="COMPLETED" and not m["simulated"]
                      and datetime.fromisoformat(m["started_at"])>=decision_time]
            assert receipts
            print(policy,event["changes"],"fresh hardware",receipts)
    if policy!="llm_guided_search":
        continue
    trials={row.candidate_id:row for row in FeedbackSummary.model_validate_json(
        (branch/"analysis/feedback.json").read_bytes()).trials}
    assert record["advisor_stopped"]
    accepted=0
    for attempt,request in enumerate(record["requests"]):
        assert request["response_schema"]=="performance-evidence-v2"
        assert request["guide_sha256"]==digest(Path("prompts/advisor_performance_v2.md").read_bytes())
        f0=request["feedback"]
        text=json.dumps(f0,ensure_ascii=False,separators=(",",":"))
        assert digest(text.encode())==request["f0_sha256"]
        assert digest((request["instruction"]+"\n"+text).encode())==request["submitted_prompt_sha256"]
        tags={row["candidate_id"]:row["parent"] for row in f0["measured_candidates"]}
        recomputed=decision_summary([trials[c] for c in tags],spec.goal,tags)
        summary=f0["decision_summary"]
        assert [row["candidate_id"] for row in summary["ranking"]]==[row["candidate_id"] for row in recomputed["ranking"]]
        for actual,expected in zip(summary["ranking"],recomputed["ranking"]):
            assert actual["weighted_score"]==expected["weighted_score"]
        assert summary["objective_leader_and_current_incumbent"]["candidate_id"]==outcome["trajectory"][0]["candidate_id"]
        print("deterministic incumbent and",len(summary["ranking"]),"feasible ranks reconciled")
        for completion in request["completions"]:
            assert completion["max_output_tokens"] == 4096 and completion["context_tokens"] == 65536
            assert completion["input_tokens"] <= 61439
            assert completion["submitted_payload_sha256"]==request["f0_sha256"]
            if "parsed_response" not in completion:
                continue
            assert completion["finish_reason"]=="stop"
            reply=EvidenceParameterReplyV2.model_validate_json(completion["raw_response"])
            assert reply.model_dump(mode="json")==request["reply"]==completion["parsed_response"]
            for proposal in reply.proposals:
                found=[event for event in record["proposal_events"] if event.get("request_attempt")==attempt
                       and event["parent"]==proposal.parent and event["changes"]==proposal.changes
                       and event["rationale"]==proposal.rationale]
                assert len(found)==1
                event,=found
                if not event["accepted"]:
                    continue
                error,resolved=resolve_evidence(
                    proposal,f0,submitted_hash=completion["submitted_prompt_sha256"],
                    f0_hash=request["f0_sha256"],scope=f0["evidence_scope"],
                    known_parents={v:k for k,v in tags.items()})
                assert not error and resolved==event["resolved_evidence"]
                parent=next(row for row in f0["measured_candidates"] if row["parent"]==proposal.parent)
                for item in resolved:
                    assert item["candidate_id"] in snapshot["seed_ids"]
                    if "/" in item["source"]:
                        run_id, artifact=item["source"].split("/",1)
                        assert artifact in manifests[run_id]["artifacts"].values()
                        assert (branch/"runs"/item["source"]).is_file()
                        assert manifests[run_id]["spec"]["candidate_id"]==item["candidate_id"]
                    else:
                        metric=item["evidence_id"].split("/",1)[1]
                        assert item["value"]==round(trials[item["candidate_id"]].metrics[metric],6)
                        if metric=="overall_pass_rate":
                            runs=[parent["quality"]["evidence_run_id"]]
                        elif metric=="package_j_per_100_tokens":
                            runs=parent["diagnostics"]["energy"]["evidence_run_ids"]
                        else:
                            runs=parent["evidence_run_ids"]
                        assert runs and all(manifests[r]["spec"]["candidate_id"]==item["candidate_id"] for r in runs)
                    print("resolved",item["evidence_id"],item["value"],item["unit"],item["scope"])
                accepted+=1
    assert accepted
print("both bounded arms, round-zero file hashes, actual v2 receipt and independent confirmations verified")
