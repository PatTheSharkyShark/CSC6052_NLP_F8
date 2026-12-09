"""Compare the opt-in thinking deployment on the exact three frozen 12d-A inputs."""
import hashlib
import json
import sys
from pathlib import Path
from time import monotonic

from edgellm.analysis.feedback_evidence import resolve_evidence
from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import AdvisorSettings, EvidenceParameterReplyV2, LocalAdvisor
from edgellm.storage.artifacts import write_atomic

folder = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path(__file__).resolve().parent
folder.mkdir(parents=True, exist_ok=True)
config = Path(sys.argv[1] if len(sys.argv) > 1 else "configs/experiments/feedback_12d_qwen4_thinking_smoke.yaml").resolve()
spec = ExperimentSpec.from_file(config)
settings = AdvisorSettings.model_validate(spec.search.settings["advisor"])
advisor = LocalAdvisor(settings, config.parent)
legal = {c.candidate_id for c in Experiment(spec, config.parent).planner.space() if c.supported}
assert len(legal) == 1728
archive = Path("results/amd_feedback_plan12c_v2/llm_guided_search/amd_feedback_plan12c_v2")
frozen = json.loads(Path("reports/plan12c_final/replay_comparison.json").read_text())
baseline = json.loads(Path("reports/plan12d_qwen4/matched_replay.json").read_text())
results = []
for row in frozen:
    if row["variant"] != "v2":
        continue
    label = row["snapshot"]
    attempt = row["attempts"][0]
    f0 = attempt["fitted_f0"]
    text = json.dumps(f0, ensure_ascii=False, separators=(",", ":"))
    prompt = attempt["instruction"]+"\n"+text
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    assert digest == attempt["prompt_sha256"]
    references = [r for r in baseline if r["snapshot"]==label and r["engine"] in ("qwen3-64k","qwen4-64k")]
    assert len(references)==2 and all(r["completions"][0]["submitted_prompt_sha256"]==digest for r in references)
    parents = {r["parent"]:r for r in f0["measured_candidates"]}
    ranking = {r["candidate_id"] for r in f0["decision_summary"]["ranking"]}
    decision = json.loads((archive/f"advisor_rounds/{f0['round']:02}.json").read_text())
    seen = {r["candidate_id"] for r in decision["feedback"]["measured_candidates"]}
    seen.update(r["candidate_id"] for r in f0.get("prior_attempts",[]) if r.get("accepted"))
    seen.update(r["candidate_id"] for r in f0.get("duplicate_results",[]))
    events = []
    record = {"snapshot":label,"prompt_sha256":digest,"events":events}
    results.append(record)

    def render(count, cap):
        tokens = count(prompt)
        if tokens > cap:
            raise ValueError(f"Frozen input with retry needs {tokens} of {cap} tokens")
        return prompt

    start = monotonic()
    try:
        reply = advisor.propose(render, folder/f"{label}.log", response_model=EvidenceParameterReplyV2)
        complete = advisor.completions[-1]
        assert complete["submitted_payload_sha256"] == attempt["f0_sha256"]
        assert advisor.completions[0]["submitted_prompt_sha256"] == digest
        assert complete["usage"]["prompt_tokens_details"]["cached_tokens"] == 0
        for item in reply.proposals:
            parent = parents.get(item.parent)
            candidate = None
            error, resolved = resolve_evidence(item, f0, submitted_hash=complete["submitted_prompt_sha256"],
                f0_hash=attempt["f0_sha256"],scope=f0["evidence_scope"],
                known_parents={tag:r["candidate_id"] for tag,r in parents.items()})
            if not parent or parent["candidate_id"] not in ranking:
                error = "ineligible_parent"
            elif not item.changes or any(not any(type(value) is type(v) and value == v
                     for v in f0["allowed_axes"].get(axis,[])) for axis,value in item.changes.items()):
                error = "invalid_axis_or_value"
            else:
                candidate = "c-"+fingerprint({**spec.fixed,**parent["parameters"],**item.changes})
                if candidate in seen:
                    error = "duplicate"
                elif candidate not in legal:
                    error = "unsupported"
                elif any(parent["parameters"].get(axis)==value for axis,value in item.changes.items()):
                    error = "unchanged_parameter"
            if error is None:
                seen.add(candidate)
            events.append({"proposal":item.model_dump(mode="json"),"candidate_id":candidate,
                           "reason":error,"resolved_refs":resolved,"accepted":error is None})
    except (OSError, ValueError, RuntimeError, KeyError, AssertionError) as error:
        record["error"] = str(error) or type(error).__name__
    finally:
        record.update(launch=advisor.launch_receipt,completions=advisor.completions,
                      elapsed_s=monotonic()-start,exited=not advisor.active)
        write_atomic(folder/"replay.json",json.dumps(results,ensure_ascii=False,indent=2)+"\n")
        print(label,record.get("error"),[(r["accepted"],r["reason"]) for r in events],flush=True)
assert len(results)==3
assert all(not r.get("error") and r["exited"] and r["completions"][-1]["reasoning_present"] for r in results)
assert any(e["accepted"] for r in results for e in r["events"])
