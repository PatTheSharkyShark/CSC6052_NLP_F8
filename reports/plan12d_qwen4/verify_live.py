"""Verify a raw Qwen4 decision resolves and produces new pinned benchmark/trace runs."""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

from edgellm.analysis.feedback_evidence import resolve_evidence
from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec
from edgellm.explorer.local_advisor import EvidenceParameterReplyV2
from edgellm.explorer.qwen4_artifacts import MODEL_ID, MANIFEST_SHA256, RUNTIME_DIR

root=Path("results/amd_feedback_12d_qwen4_smoke_v1")
config=Path("configs/experiments/feedback_12d_qwen4_smoke.yaml").resolve()
spec=ExperimentSpec.from_file(config)
benchmark=spec.runtimes["llama_cpp"].settings
benchmark_binary=(config.parent/benchmark["binary"]).resolve()
comparison=json.loads((root/"comparison.json").read_text())
snap=json.loads((root/"round0_snapshot.json").read_text())
assert snap["legal_pool_size"]==1728 and len(snap["seed_ids"])==9
all_launches=[]
verified=[]
for policy,outcome in comparison["policies"].items():
    arm=root/policy/root.name
    assert len(outcome["trajectory"])==2 and 0 < outcome["followups_evaluated"]<=9
    assert outcome["final"]["status"]=="VALIDATED"
    manifests={p.parent.name:json.loads(p.read_text()) for p in arm.glob("runs/*/manifest.json")}
    for run, files in snap["raw_runs"].items():
        for name,digest in files.items():
            assert sha256((arm/"runs"/run/name).read_bytes()).hexdigest()==digest
    assert all(manifests[run]["status"]=="COMPLETED" and not manifests[run]["simulated"]
               for run in outcome["final"]["confirmation_run_ids"])
    if policy!="llm_guided_search":
        continue
    decision=json.loads((arm/"advisor_rounds/01.json").read_text())
    assert decision["advisor_stopped"]
    decided=datetime.fromisoformat(decision["decided_at"])
    for number,attempt in enumerate(decision["requests"]):
        assert attempt["advisor_model"]["model_id"]==MODEL_ID
        assert attempt["response_schema"]=="performance-evidence-v2"
        launch=attempt["advisor_launch"]
        assert launch["exited"] and launch["offloaded_layers"]==[41,41]
        assert launch["artifacts"]["manifest_sha256"]==MANIFEST_SHA256
        assert len(launch["artifacts"]["shards"])==3
        assert launch["argv"][0]==str(RUNTIME_DIR/"llama-server")
        assert launch["argv"][2].endswith(".sock") and "--no-cache-prompt" in launch["argv"]
        assert all(path.startswith(str(RUNTIME_DIR)) or path.startswith("/opt/venvs/rocm102-venv/")
                   for path in launch["libraries"])
        all_launches.append(launch)
        f0=attempt["feedback"]
        text=json.dumps(f0,ensure_ascii=False,separators=(",",":"))
        digest=sha256(text.encode()).hexdigest()
        assert digest==attempt["f0_sha256"]
        for completion in attempt["completions"]:
            assert completion["submitted_payload_sha256"]==digest
            assert sha256((completion["submitted_instruction"]+"\n"+text).encode()).hexdigest()==completion["submitted_prompt_sha256"]
            if "parsed_response" not in completion:
                continue
            assert completion["finish_reason"]=="stop" and completion["input_tokens"]<=61439
            assert completion["context_tokens"]==65536 and completion["max_output_tokens"]==4096
            assert completion["usage"]["prompt_tokens"]==completion["input_tokens"]
            assert completion["usage"]["prompt_tokens_details"]["cached_tokens"]==0
            reply=EvidenceParameterReplyV2.model_validate_json(completion["raw_response"])
            assert reply.model_dump(mode="json")==attempt["reply"]==completion["parsed_response"]
            for proposal in reply.proposals:
                events=[event for event in decision["proposal_events"] if event["request_attempt"]==number
                        and event["parent"]==proposal.parent and event["changes"]==proposal.changes
                        and event["rationale"]==proposal.rationale]
                assert len(events)==1
                event,=events
                if not event["accepted"]:
                    continue
                error,resolved=resolve_evidence(proposal,f0,submitted_hash=completion["submitted_prompt_sha256"],
                    f0_hash=digest,scope=f0["evidence_scope"],
                    known_parents={row["parent"]:row["candidate_id"] for row in f0["measured_candidates"]})
                assert not error and resolved==event["resolved_evidence"]
                receipts={m["spec"]["profile"]:m["run_id"] for m in manifests.values()
                          if m["spec"]["candidate_id"]==event["candidate_id"] and not m["simulated"]
                          and m["status"]=="COMPLETED" and datetime.fromisoformat(m["started_at"])>=decided}
                assert {"benchmark","quality"}<=receipts.keys(), receipts
                descendants={"c-"+fingerprint(child["parameters"]) for child in decision["proposals"]
                             if child["parent_candidate_id"]==event["candidate_id"]}
                diagnostics=[m for m in manifests.values()
                             if m["spec"]["candidate_id"] in descendants|{event["candidate_id"]}
                             and m["spec"]["profile"]=="deep_profile" and not m["simulated"]
                             and m["status"]=="COMPLETED" and datetime.fromisoformat(m["started_at"])>=decided
                             and any(name.endswith("_kernel_trace.csv") and (arm/"runs"/m["run_id"]/name).stat().st_size
                                     for name in m["artifacts"].values())]
                assert diagnostics, "No new diagnostic measurement in the accepted anchor lineage"
                for measured in [manifests[receipts["benchmark"]], *diagnostics]:
                    assert measured["runtime"]["offloaded_layers"][0]>0
                    assert measured["runtime"]["binary"]==str(benchmark_binary)
                    assert measured["runtime"]["revision"]==benchmark["revision"]
                    assert measured["spec"]["parameters"]["context_capacity_tokens"]==32768
                    assert measured["spec"]["parameters"]["max_output_tokens"]==256
                verified.append({"candidate_id":event["candidate_id"],"changes":event["changes"],
                                 "profiles":receipts,
                                 "diagnostic_lineage":[{"candidate_id":m["spec"]["candidate_id"],"run_id":m["run_id"]}
                                                       for m in diagnostics],
                                 "request_sha256":completion["submitted_prompt_sha256"]})
assert verified and set(comparison["policies"])=={"llm_guided_search","heuristic_local_search"}
store=Path(__file__).resolve().parent
(store/"live_receipts.json").write_text(json.dumps({"accepted_anchors":verified,"launches":all_launches},indent=2)+"\n")
print(json.dumps(verified,indent=2))
print("Q4 PASS: actual Qwen4 V2, accepted direct anchors, subsequent ROCm benchmark and diagnostic captures, held-out confirmations")
