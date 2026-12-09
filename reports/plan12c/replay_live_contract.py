"""Check the revised instruction with the actual 12c evidence schema and F0."""
import json
from pathlib import Path

from edgellm.analysis.feedback_evidence import evidence_error
from edgellm.core.schema import ExperimentSpec
from edgellm.explorer.local_advisor import AdvisorSettings, EvidenceParameterReply, LocalAdvisor, performance_instruction

config = Path("configs/experiments/feedback_12c.yaml").resolve()
advisor = LocalAdvisor(AdvisorSettings.model_validate(ExperimentSpec.from_file(config).search.settings["advisor"]), config.parent)
root = Path("results/amd_feedback_plan12c_v2/llm_guided_search/amd_feedback_plan12c_v2")
payload = json.loads((root / "advisor_rounds/01.json").read_text())["requests"][0]["feedback"]
instruction = performance_instruction(Path("advisor_prompt_guide.md").read_text(), require_evidence_refs=True)
prompt = instruction + "\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
out = Path("reports/plan12c")

def render(count, limit):
    if count(prompt) > limit:
        raise ValueError("Actual F0 cannot fit without modification")
    return prompt

result = {"f0_source": str(root / "advisor_rounds/01.json"), "request_index": 0, "instruction": instruction}
try:
    reply = advisor.propose(render, out / "revised-live-contract-server.log", response_model=EvidenceParameterReply)
    result["evidence_checks"] = [evidence_error(item, payload) for item in reply.proposals]
    print(result["evidence_checks"])
finally:
    result["completions"] = advisor.completions
    with (out / "revised-live-contract.json").open("x") as stream:
        json.dump(result, stream, indent=2)
