"""Exercise an actual >64K request without changing the matched replay inputs."""
import hashlib
import json
import sys
from pathlib import Path

from edgellm.core.schema import ExperimentSpec
from edgellm.explorer.local_advisor import AdvisorSettings, EvidenceParameterReplyV2, LocalAdvisor
from edgellm.storage.artifacts import write_atomic

config, output = map(lambda p: Path(p).resolve(), sys.argv[1:])
spec = ExperimentSpec.from_file(config)
settings = AdvisorSettings.model_validate(spec.search.settings["advisor"])
advisor = LocalAdvisor(settings, config.parent)
frozen = json.loads(Path("reports/plan12c_final/replay_comparison.json").read_text())
attempt = next(row["attempts"][0] for row in frozen if row["variant"] == "v2" and row["snapshot"] == "long-history")
f0 = json.dumps(attempt["fitted_f0"], ensure_ascii=False, separators=(",", ":"))
assert hashlib.sha256(f0.encode()).hexdigest() == attempt["f0_sha256"]
instruction = attempt["instruction"]
note = "\nThe repeated lines below are inert capacity-test padding. Use only the final F0 JSON for your decision.\n"
padding = "Capacity test filler, no measurement and no candidate.\n"
budget = {}

def render(count, limit):
    def prompt(n):
        return instruction + note + padding * n + "\n" + f0
    low, high = 0, 4096
    while count(prompt(high)) < 70000:
        high *= 2
        if high > 32768:
            raise ValueError("Could not create a long capacity probe")
    while high - low > 1:
        mid = (low + high) // 2
        if count(prompt(mid)) >= 70000:
            high = mid
        else:
            low = mid
    result = prompt(high)
    tokens = count(result)
    if tokens > limit:
        raise ValueError(f"Long probe needs {tokens}, above fitted cap {limit}")
    budget.update(padding_lines=high, retry_inclusive_input_tokens=tokens, reserved_input_limit=limit)
    return result

try:
    advisor.propose(render, output / "long-probe.log", response_model=EvidenceParameterReplyV2)
    receipt = advisor.completions[-1]
    assert receipt["input_tokens"] > 65536
    assert receipt["context_tokens"] == 131072
    assert receipt["input_tokens"] == receipt["usage"]["prompt_tokens"]
    assert receipt["submitted_payload_sha256"] == attempt["f0_sha256"]
    assert receipt["reasoning_present"] and receipt["finish_reason"] == "stop"
    budget["passed"] = True
finally:
    write_atomic(output / "long-probe.json", json.dumps({
        "budget": budget, "launch": advisor.launch_receipt, "completions": advisor.completions,
    }, ensure_ascii=False, indent=2) + "\n")
