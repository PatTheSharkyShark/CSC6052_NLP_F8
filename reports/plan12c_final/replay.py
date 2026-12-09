"""Matched v1/v2 replay on three previously unused Plan 12c decision inputs."""
import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path
from time import monotonic

from edgellm.analysis.feedback_evidence import decision_summary, evidence_error, exposed_summary, resolve_evidence
from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec, FeedbackSummary
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import (
    AdvisorSettings, EvidenceParameterReply, EvidenceParameterReplyV2, LocalAdvisor, performance_instruction,
)
from edgellm.storage.artifacts import write_atomic

out = Path(sys.argv[1])
out.mkdir(parents=True,exist_ok=True)
target = out / "replay_comparison.json"
if target.exists():
    raise FileExistsError(target)

def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def save(path,value):
    write_atomic(path,json.dumps(value,indent=2,ensure_ascii=False)+"\n")

root = Path("results/amd_feedback_plan12c_v2/llm_guided_search/amd_feedback_plan12c_v2")
config = Path("configs/experiments/feedback_12c_final_smoke.yaml").resolve()
spec = ExperimentSpec.from_file(config)
v1_guide = Path("advisor_prompt_guide.md").read_text()
v2_guide = Path("prompts/advisor_performance_v2.md").read_text()
settings = AdvisorSettings.model_validate(spec.search.settings["advisor"])
trials = {t.candidate_id:t for t in FeedbackSummary.model_validate_json(
    (root/"analysis/feedback.json").read_bytes()).trials}
pool = {c.candidate_id for c in Experiment(spec,config.parent).planner.space() if c.supported}
assert len(pool)==1728
advisor = LocalAdvisor(settings,config.parent)
selections = []
snapshots = []
for label, number, index in (("partial-offload",1,0),("retry",1,2),("long-history",2,0)):
    path=root/f"advisor_rounds/{number:02}.json"
    decision=json.loads(path.read_text())
    archived=decision["requests"][index]
    frozen=archived["feedback"]
    f0_sha=digest(encode(frozen))
    assert f0_sha==archived["f0_sha256"]
    selections.append({"snapshot":label,"round":number,"request_index":index,"archive":str(path),
                       "f0_sha256":f0_sha,
                       "selection_rule":"First fresh 12c request with partial offload, last Round 1 retry, first Round 2 ranked request"})
    snapshots.append((label,number,archived,decision["feedback"]))
save(out/"selection.json",{"snapshots":selections,"guides":{"v1":digest(v1_guide),"v2":digest(v2_guide)},
                           "settings":settings.model_dump(mode="json"),"max_duplicate_retries":2})
results=[]
for label,number,archived,full in snapshots:
    frozen=archived["feedback"]
    remaining=frozen["max_proposals"]
    parent_rows={row["parent"]:row for row in frozen["measured_candidates"]}
    tags={row["candidate_id"]:tag for tag,row in parent_rows.items()}
    measured={row["candidate_id"] for row in full["measured_candidates"]}
    seen=set(measured)
    seen.update(row["candidate_id"] for row in frozen.get("prior_attempts",[]) if row.get("accepted"))
    seen.update(row["candidate_id"] for row in frozen.get("duplicate_results",[]))
    # Only the history exposed at this original decision is used for comparisons.
    ordered=exposed_summary(decision_summary([trials[cid] for cid in tags],spec.goal,tags),set(tags))
    ordered["scope"]="frozen_submitted_development_subset"
    feasible={row["candidate_id"] for row in ordered["ranking"]}
    for version, schema in (("v1",EvidenceParameterReply),("v2",EvidenceParameterReplyV2)):
        record={"snapshot":label,"variant":version,"common_f0_sha256":digest(encode(frozen)),
                "attempts":[],"schema":schema.__name__}
        results.append(record)
        accepted=set()
        previous=[]
        duplicate_rows=[]
        for index in range(3):
            if len(accepted)>=remaining:
                break
            payload=deepcopy(frozen)
            payload["max_proposals"]=remaining-len(accepted)
            payload["prior_attempts"].extend(previous)
            payload["duplicate_results"].extend(duplicate_rows)
            instruction=archived["instruction"]
            if version=="v2":
                instruction=performance_instruction(v2_guide,require_evidence_refs=True,id_only=True)
                payload["decision_summary"]=ordered
                payload["evidence_scope"]={"experiment_id":root.name,"branch":"llm_guided_search",
                                           "round":number,"attempt":index}
                payload["pair_evidence"]=[p for p in payload.get("pair_evidence",[]) if set(p["candidate_ids"])<=set(tags)]
            if previous:
                instruction="Retry with a different legal configuration. Inspect prior_attempts and duplicate_results. "+instruction
            text=encode(payload)
            prompt=instruction+"\n"+text
            def render(count,limit):
                tokens=count(prompt)
                if tokens>limit:
                    raise ValueError(f"Frozen replay needed {tokens} tokens, limit {limit}")
                return prompt

            start=monotonic()
            attempt={"index":index,"f0_sha256":digest(text),"prompt_sha256":digest(prompt),
                     "instruction":instruction,"fitted_f0":payload,"validation":[]}
            record["attempts"].append(attempt)
            try:
                reply=advisor.propose(render,out/f"{label}-{version}-{index}.log",response_model=schema)
                for proposal in reply.proposals:
                    event=proposal.model_dump(mode="json")
                    parent=parent_rows.get(proposal.parent)
                    cid=None
                    child_id=None
                    reason=None
                    resolved=[]
                    if parent is None:
                        reason="unknown_parent"
                    else:
                        cid=parent["candidate_id"]
                        child_id="c-"+fingerprint({**spec.fixed,**parent["parameters"],**proposal.changes})
                        if not proposal.changes or any(
                            not any(type(value) is type(v) and value==v for v in payload["allowed_axes"].get(axis,()))
                            for axis,value in proposal.changes.items()):
                            reason="invalid_axis_or_value"
                        elif child_id in seen|accepted:
                            reason="duplicate"
                            if child_id in measured and child_id not in {p["candidate_id"] for p in duplicate_rows}:
                                duplicate_rows.append({"candidate_id":child_id,"parameters":trials[child_id].parameters,
                                                       "metrics":trials[child_id].metrics})
                        elif child_id not in pool:
                            reason="unsupported"
                        elif version=="v2" and cid not in feasible:
                            reason="parent_not_feasible"
                        elif any(parent["parameters"].get(axis)==value for axis,value in proposal.changes.items()):
                            reason="unchanged_parameter"
                        elif version=="v1":
                            reason=evidence_error(proposal,payload)
                        else:
                            reason,resolved=resolve_evidence(
                                proposal,payload,submitted_hash=advisor.completions[-1]["submitted_prompt_sha256"],
                                f0_hash=attempt["f0_sha256"],scope=payload["evidence_scope"],
                                known_parents={tag:r["candidate_id"] for tag,r in parent_rows.items()})
                    if reason is None and len(accepted)>=remaining:
                        reason="limit"
                    if reason is None:
                        accepted.add(child_id)
                    event.update({"accepted":reason is None,"reason":reason,"candidate_id":child_id,
                                  "resolved_evidence":resolved})
                    attempt["validation"].append(event)
                previous.extend(attempt["validation"])
            except (OSError,ValueError,RuntimeError,KeyError) as error:
                attempt["error"]=str(error)
            attempt["completions"]=advisor.completions
            attempt["elapsed_s"]=monotonic()-start
            save(target,results)
            print(label,version,index,[r["reason"] or "accepted" for r in attempt["validation"]],
                  attempt.get("error",""),flush=True)
