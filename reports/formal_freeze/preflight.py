"""Check the frozen Advisor slot and shared completion allowance once."""
import json
import sys
from pathlib import Path

from edgellm.core.schema import ExperimentSpec, Record
from edgellm.explorer.local_advisor import AdvisorSettings, LocalAdvisor


class SmokeReply(Record):
    ready: bool


config = Path(sys.argv[1]).resolve()
output = Path(sys.argv[2])
spec = ExperimentSpec.from_file(config)
settings = AdvisorSettings.model_validate(spec.search.settings["advisor"])
advisor = LocalAdvisor(settings, config.parent)
budget = {}


def render(count, limit):
    prompt = 'Return the JSON object {"ready": true}. This is a connectivity check.'
    budget.update(input_limit=limit, retry_inclusive_input_tokens=count(prompt))
    assert limit == 73727
    assert budget["retry_inclusive_input_tokens"] < limit
    return prompt


try:
    reply = advisor.propose(render, output / "advisor-server.log", response_model=SmokeReply)
    receipt = advisor.completions[-1]
    assert reply.ready and receipt["context_tokens"] == 131072
    assert receipt["max_output_tokens"] == 57344 and receipt["reasoning_budget_tokens"] == 32768
    assert receipt["input_tokens"] == receipt["usage"]["prompt_tokens"]
    budget["passed"] = True
finally:
    (output / "advisor-preflight.json").write_text(json.dumps({
        "budget": budget, "launch": advisor.launch_receipt, "completions": advisor.completions,
    }, indent=2) + "\n")
