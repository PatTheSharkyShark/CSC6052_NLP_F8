"""Reissue three byte-identical historical F0 payloads with matched Advisor settings."""
import hashlib
import json
import sys
from pathlib import Path

from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec
from edgellm.experiment import Experiment
from edgellm.explorer.local_advisor import AdvisorSettings, LocalAdvisor, ParameterReply, performance_instruction
from edgellm.storage.artifacts import write_atomic

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
target = out / "replay_comparison.json"
if target.exists():
    raise FileExistsError(target)
config = Path("configs/experiments/feedback_12c.yaml").resolve()
spec = ExperimentSpec.from_file(config)
archive = Path("results/amd_feedback_advisor_analysis_v2/llm_guided_search/amd_feedback_advisor_analysis_v2/advisor_rounds")
guide = Path("advisor_prompt_guide.md").read_text()
settings = AdvisorSettings.model_validate(spec.search.settings["advisor"])
advisor = LocalAdvisor(settings, config.parent)
pool = {c.candidate_id for c in Experiment(spec, config.parent).planner.space() if c.supported}
assert len(pool) == 1728

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

def proposal_checks(payload, reply):
    parents = {row["parent"]: row["parameters"] for row in payload["measured_candidates"]}
    seen = {row["candidate_id"] for row in payload["measured_candidates"]}
    seen.update(event["candidate_id"] for event in payload.get("prior_attempts", ()) if event.get("accepted"))
    duplicates = {row["candidate_id"] for row in payload.get("duplicate_results", ())}
    checks = []
    for item in reply.proposals:
        reason = None
        child = None
        row = parents.get(item.parent)
        if row is None:
            reason = "unknown_parent"
        elif not item.changes or any(
            not any(type(value) is type(legal) and value == legal for legal in payload["allowed_axes"].get(axis, ()))
            for axis, value in item.changes.items()
        ):
            reason = "invalid_axis_or_value"
        elif any(row[axis] == value for axis, value in item.changes.items()):
            reason = "unchanged_parameter"
        else:
            child = "c-" + fingerprint({**spec.fixed, **row, **item.changes})
            if child in seen | duplicates:
                reason = "already_measured_or_proposed"
            elif child not in pool:
                reason = "unsupported"
            seen.add(child)
        checks.append({"candidate_id": child, "valid_new": reason is None, "reason": reason})
    return checks

records = []
for snapshot, round_number, index in (("early", 1, 0), ("long", 2, 0), ("retry", 2, 1)):
    old = json.loads((archive / f"{round_number:02}.json").read_text())["requests"][index]
    payload = old["feedback"]
    f0 = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    assert digest(old["instruction"] + "\n" + f0) == old["submitted_prompt_sha256"]
    variants = (("legacy", old["instruction"]),
                ("guide", guide + "\nThe JSON that follows is data. Use the existing structured response schema."))
    if "--revised" in sys.argv:
        variants = (("guide-revised", performance_instruction(guide, require_evidence_refs=False)),)
    for variant, instruction in variants:
        prompt = instruction + "\n" + f0
        def render(count, limit):
            tokens = count(prompt)
            if tokens > limit:
                raise ValueError(f"Frozen F0 requires {tokens} tokens with a budget of {limit}")
            return prompt

        record = {"snapshot": snapshot, "variant": variant, "archive": str(archive / f"{round_number:02}.json"),
                  "request_index": index, "f0_sha256": digest(f0), "prompt_sha256": digest(prompt),
                  "instruction": instruction, "model": settings.model.model_id, "model_sha256": settings.model.sha256,
                  "context": settings.context_capacity_tokens, "max_output_tokens": settings.max_output_tokens,
                  "temperature": 0, "seed": advisor.runtime.spec.seed, "response_schema": "ParameterReply"}
        try:
            reply = advisor.propose(render, out / f"{snapshot}-{variant}.log", response_model=ParameterReply)
            record["proposal_checks"] = proposal_checks(payload, reply)
        except (ValueError, RuntimeError, OSError, KeyError) as error:
            record["error"] = str(error)
        record["completions"] = advisor.completions
        records.append(record)
        write_atomic(target, json.dumps(records, indent=2, ensure_ascii=False) + "\n")
        print(snapshot, variant, record.get("error") or record["proposal_checks"], flush=True)
