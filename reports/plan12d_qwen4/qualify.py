"""Run qualified Qwen4 and matched Qwen3 on exact archived V2 requests."""
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic

from edgellm.analysis.feedback_evidence import resolve_evidence
from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import AdvisorSettings, EvidenceParameterReplyV2, LocalAdvisor, _qwen4_gpu_processes
from edgellm.storage.artifacts import write_atomic

folder = Path(__file__).resolve().parent
old_path = Path("configs/experiments/feedback_12c_final_smoke.yaml").resolve()
new_path = old_path.with_name("feedback_12d_qwen4_smoke.yaml")
old = ExperimentSpec.from_file(old_path)
new = ExperimentSpec.from_file(new_path)
old_mapping, new_mapping = (spec.model_dump(mode="json") for spec in (old, new))
for mapping in (old_mapping,new_mapping):
    mapping.pop("experiment_id")
    mapping["search"]["settings"].pop("advisor")
assert old_mapping == new_mapping
model3 = AdvisorSettings.model_validate(old.search.settings["advisor"])
model4 = AdvisorSettings.model_validate(new.search.settings["advisor"])
assert model4.yarn_original_context_tokens is None
assert model3.context_capacity_tokens == model4.context_capacity_tokens == 65536
assert model3.max_output_tokens == model4.max_output_tokens == 4096
pool = {candidate.candidate_id for candidate in Experiment(new,new_path.parent).planner.space() if candidate.supported}
assert len(pool) == 1728

def save(name, value):
    write_atomic(folder/name, json.dumps(value,ensure_ascii=False,indent=2)+"\n")

def digest(text):
    return sha256(text.encode()).hexdigest()

save("effective_config_diff.json", {"differences":["experiment_id","search.settings.advisor"],
    "qwen3":model3.model_dump(mode="json"),"qwen4":model4.model_dump(mode="json"),
    "benchmark_fixed":new.fixed,"legal_candidates":len(pool),"goal":new.goal.model_dump(mode="json"),
    "profiles":{name:item.model_dump(mode="json") for name,item in new.profiles.items()}})
history = folder.parent/"plan12c_final/replay_comparison.json"
matched = {row["snapshot"]:row["attempts"][0] for row in json.loads(history.read_text()) if row["variant"]=="v2"}
assert set(matched)=={"partial-offload","retry","long-history"}
runtime3 = LocalAdvisor(model3,new_path.parent,disable_prompt_cache=True)
runtime4 = LocalAdvisor(model4,new_path.parent,disable_prompt_cache=True)
runtime4short = LocalAdvisor(model4.model_copy(update={"context_capacity_tokens":32768}),new_path.parent)
root = Path("results/amd_feedback_plan12c_v2/llm_guided_search/amd_feedback_plan12c_v2")
records=[]

def execute(label, engine, runtime):
    snapshot = matched[label]
    f0 = snapshot["fitted_f0"]
    body = json.dumps(f0,ensure_ascii=False,separators=(",",":"))
    prompt = snapshot["instruction"]+"\n"+body
    assert digest(prompt)==snapshot["prompt_sha256"]
    assert digest(body)==snapshot["f0_sha256"]
    parent_rows={row["parent"]:row for row in f0["measured_candidates"]}
    scope=f0["evidence_scope"]
    source=json.loads((root/f"advisor_rounds/{f0['round']:02}.json").read_text())
    seen={row["candidate_id"] for row in source["feedback"]["measured_candidates"]}
    seen.update(row["candidate_id"] for row in f0.get("prior_attempts",[]) if row.get("accepted"))
    seen.update(row["candidate_id"] for row in f0.get("duplicate_results",[]))
    feasible={row["candidate_id"] for row in f0["decision_summary"]["ranking"]}
    evaluated=[]
    budget={}
    def render(count, cap):
        budget.update(reserved_input_limit=cap, prompt_plus_retry_token_upper=count(prompt))
        if budget["prompt_plus_retry_token_upper"]>cap:
            raise ValueError("The exact shared F0 exceeds measured context capacity")
        return prompt
    record={"snapshot":label,"engine":engine,"model":runtime.model.model_id,
            "prompt_sha256":digest(prompt),"f0_sha256":digest(body),
            "source":str(history),"sampling":{"temperature":0,"seed":runtime.runtime.spec.seed,"cache_prompt":False},
            "budget":budget,"validation":evaluated}
    records.append(record)
    start=monotonic()
    try:
        _qwen4_gpu_processes(require_idle=True)
        reply=runtime.propose(render,folder/f"{engine}-{label}.log",response_model=EvidenceParameterReplyV2)
        completed=runtime.completions[-1]
        if completed["submitted_payload_sha256"]!=record["f0_sha256"]:
            raise RuntimeError("Qwen replay submitted an unexpected F0")
        if completed["usage"]["prompt_tokens"]!=completed["input_tokens"]:
            raise RuntimeError("Qwen replay tokenizer and usage disagree")
        if completed["usage"]["prompt_tokens_details"]["cached_tokens"]!=0:
            raise RuntimeError("Qwen replay used cached prompt tokens")
        for item in reply.proposals:
            reason,resolved=resolve_evidence(item,f0,submitted_hash=completed["submitted_prompt_sha256"],
                    f0_hash=record["f0_sha256"],scope=scope,
                    known_parents={tag:row["candidate_id"] for tag,row in parent_rows.items()})
            parent=parent_rows.get(item.parent)
            cid=None
            if parent is None:
                reason="unknown_parent"
            elif parent["candidate_id"] not in feasible:
                reason="parent_not_feasible"
            elif not item.changes or any(not any(type(val) is type(v) and val==v for v in f0["allowed_axes"].get(axis,()))
                                         for axis,val in item.changes.items()):
                reason="invalid_axis_or_value"
            else:
                cid="c-"+fingerprint({**new.fixed,**parent["parameters"],**item.changes})
                if cid in seen:
                    reason="duplicate"
                elif cid not in pool:
                    reason="unsupported"
                elif any(parent["parameters"].get(axis)==val for axis,val in item.changes.items()):
                    reason="unchanged_parameter"
            if reason is None:
                seen.add(cid)
            evaluated.append({"parent":item.parent,"changes":item.changes,"candidate_id":cid,
                              "accepted":reason is None,"reason":reason,"resolved_refs":resolved})
    except (OSError,ValueError,RuntimeError,KeyError) as error:
        record["error"]=str(error)
    finally:
        record.update(completions=runtime.completions,launch=runtime.launch_receipt,
                      elapsed_s=monotonic()-start,exited=not runtime.active)
        save("matched_replay.json",records)
        save("launch_receipts.json",[r["launch"] for r in records if r["launch"]])
    print(engine,label,record.get("error") or [(x["changes"],x["reason"]) for x in evaluated],flush=True)
    return record

q1=execute("partial-offload","qwen4-32k",runtime4short)
if q1.get("error"):
    raise SystemExit("Q1 failed; inspect receipt")
runtime4._verified_file=runtime4short._verified_file
q2=execute("long-history","qwen4-64k",runtime4)
if q2.get("error") or q2["completions"][-1]["input_tokens"]<=32768:
    raise SystemExit("Q2 failed or did not exceed 32K; inspect receipt")
for label in ("partial-offload","retry","long-history"):
    if label!="long-history":
        execute(label,"qwen4-64k",runtime4)
    execute(label,"qwen3-64k",runtime3)
q3=[r for r in records if r["engine"].endswith("64k")]
assert len(q3)==6 and all(not r.get("error") and r["exited"] for r in q3)
save("qualification.json",{"Q0":"PASS","Q1":"PASS","Q2":"PASS","Q3_execution":"PASS","Q4":"PENDING"})
