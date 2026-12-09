"""Replay the exact archived F0 with the revised response contract."""
import hashlib
import json
import sys
from pathlib import Path

from edgellm.core.schema import ExperimentSpec
from edgellm.explorer.local_advisor import ANALYSIS_INSTRUCTION, AdvisorSettings, LocalAdvisor, ParameterReply

config = Path("configs/experiments/feedback_advisor_analysis.yaml").resolve()
settings = AdvisorSettings.model_validate(ExperimentSpec.from_file(config).search.settings["advisor"])
out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / str(settings.context_capacity_tokens)
out.mkdir(exist_ok=True)
if any((out / name).exists() for name in ("round1-server.log", "round1-replay.json")):
    raise FileExistsError(f"Choose a fresh replay output directory: {out}")
archive = Path("results/amd_feedback_12b_verified_v2/llm_guided_search/amd_feedback_12b_verified_v2/advisor_rounds/01.json")
original = json.loads(archive.read_text())["requests"][0]
f0 = json.dumps(original["feedback"], ensure_ascii=False, separators=(",", ":"))
digest = lambda value: hashlib.sha256(value.encode()).hexdigest()
assert digest(original["instruction"] + "\n" + f0) == original["submitted_prompt_sha256"]
instruction = original["instruction"].replace(
    "then explain the change in at most 160 characters.", "then explain the change and its trade-offs."
) + ANALYSIS_INSTRUCTION
prompt = instruction + "\n" + f0
advisor = LocalAdvisor(settings, config.parent)


def render(count, limit):
    if count(prompt) > limit:
        raise ValueError("Exact archived F0 exceeds the reserved context")
    return prompt


try:
    reply = advisor.propose(render, out / "round1-server.log", response_model=ParameterReply)
    assert len(reply.proposals) == 2
finally:
    (out / "round1-replay.json").write_text(json.dumps({
        "archive": str(archive), "original_prompt_sha256": original["submitted_prompt_sha256"],
        "exact_f0_sha256": digest(f0), "replay_instruction": instruction,
        "completions": advisor.completions,
    }, indent=2) + "\n")
print([len(item.rationale) for item in reply.proposals])
