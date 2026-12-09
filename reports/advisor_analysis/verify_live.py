"""Verify measured anchor lineage and the actual response envelope."""
import json
import sys
from datetime import datetime
from pathlib import Path

from edgellm.explorer.local_advisor import ParameterReply

root = Path(sys.argv[1])
arm = root / "llm_guided_search" / root.name
manifests = [json.loads(path.read_text()) for path in arm.glob("runs/*/manifest.json")]
for path in sorted((arm / "advisor_rounds").glob("[0-9][0-9].json")):
    decision = json.loads(path.read_text())
    proposals = []
    for request in decision["requests"]:
        for completion in request["completions"]:
            assert completion["context_tokens"] == 65536
            assert completion["max_output_tokens"] == 4096
            assert completion["input_tokens"] <= 65536 - 4096 - 1
            if "parsed_response" not in completion:
                continue
            assert completion["finish_reason"] == "stop"
            parsed = ParameterReply.model_validate_json(completion["raw_response"]).model_dump(mode="json")
            assert parsed == completion["parsed_response"] == request["reply"]
            assert completion["usage"]["prompt_tokens"] == completion["input_tokens"]
            proposals.extend(parsed["proposals"])
            print(path.stem, "prompt/output tokens", completion["input_tokens"],
                  completion["usage"]["completion_tokens"], "rationale characters",
                  [len(item["rationale"]) for item in parsed["proposals"]])
    assert proposals
    for event in decision["proposal_events"]:
        if not event["accepted"]:
            continue
        found = [m["run_id"] for m in manifests
                 if m["spec"]["candidate_id"] == event["candidate_id"]
                 and m["status"] == "COMPLETED" and not m["simulated"]
                 and m["spec"]["profile"] == "benchmark"
                 and datetime.fromisoformat(m["started_at"]).timestamp() >= path.stat().st_mtime - 0.01]
        assert found, (path, event["candidate_id"])
        print(path.stem, event["changes"], "fresh hardware benchmark", *found)
