import hashlib
import json
from types import SimpleNamespace

import pytest

from edgellm.explorer import local_advisor
from edgellm.explorer.local_advisor import LocalAdvisor, ParameterChange, ParameterReply


def test_proposal_rationale_limit():
    payload = {"parent": "parent-1", "changes": {"threads": 8},
               "expected_impact": "Lower TPOT", "validation_focus": "Measure TPOT"}
    assert len(ParameterChange.model_validate({**payload, "rationale": "a" * 2048}).rationale) == 2048
    with pytest.raises(ValueError, match="2048"):
        ParameterChange.model_validate({**payload, "rationale": "a" * 2049})


@pytest.mark.parametrize("second_finish", ["stop", "length"])
def test_incomplete_completion_is_archived_and_retried(tmp_path, monkeypatch, second_finish):
    model = tmp_path / "model"
    model.write_bytes(b"fixture")
    log = tmp_path / "server.log"
    log.touch()
    payload = {
        "observations": ["Parent 1 measured 8 ms/token."],
        "bottleneck_hypotheses": ["Decode may be memory bound."],
        "conclusions": ["Compare KV formats."],
        "uncertainties": ["Profile does not establish causality."],
        "proposals": [{
            "parent": "parent-1", "changes": {"kv_cache_precision": "q8_0"},
            "rationale": "The measured TPOT provides a baseline for the KV precision comparison. " * 4,
            "expected_impact": "Potentially lower TPOT.",
            "validation_focus": "Measure TPOT and quality on the same workload.",
        }],
    }
    raw = json.dumps(payload)
    prompts = []
    finishes = iter(["length", second_finish])

    def complete(prompt, schema):
        prompts.append(prompt)
        return {"choices": [{"finish_reason": next(finishes), "message": {"content": raw}}],
                "usage": {"completion_tokens": 100}}

    advisor = LocalAdvisor.__new__(LocalAdvisor)
    advisor.model = SimpleNamespace(path=model, sha256=hashlib.sha256(model.read_bytes()).hexdigest())
    advisor._verified_file = None
    advisor.yarn_original_context = None
    advisor.runtime = SimpleNamespace(
        spec=SimpleNamespace(context_capacity_tokens=32768, max_output_tokens=4096),
        _process=SimpleNamespace(pid=123), capabilities=lambda: {"device": "test"}, load=lambda *_, **kw: None,
        unload=lambda: None, chat_context_capacity=lambda: 32768,
        count_json_prompt_tokens=lambda text, _: len(text), complete_json_response=complete,
    )
    monkeypatch.setattr(local_advisor, "verify_layer_offload", lambda *_: None)

    def render(count, limit):
        assert limit == 32768 - 4096 - 1
        assert count("F0") > 2
        return "F0"

    if second_finish == "stop":
        reply = advisor.propose(render, log, response_model=ParameterReply)
        assert len(reply.proposals[0].rationale) > 160
        assert advisor.completions[1]["parsed_response"] == reply.model_dump(mode="json")
    else:
        with pytest.raises(RuntimeError, match="after two generations"):
            advisor.propose(render, log, response_model=ParameterReply)
        assert "parsed_response" not in advisor.completions[1]
    assert len(prompts) == 2 and prompts[1].endswith(prompts[0])
    assert advisor.completions[0]["raw_response"] == raw
    assert "parsed_response" not in advisor.completions[0]
