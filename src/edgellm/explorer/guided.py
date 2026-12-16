import subprocess
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from time import monotonic

import yaml

from edgellm.analysis.feedback_evidence import decision_summary, evidence_error, parent_evidence, resolve_evidence, single_axis_pairs
from edgellm.analysis.resources import feedback_resources
from edgellm.analysis.recommend import PACKAGE_ENERGY, rank_feasible, rank_trials, scoring_metrics, weighted_scores
from edgellm.core.planner import fingerprint
from edgellm.explorer.heuristic import DirectAnchorPolicy
from edgellm.explorer.local_advisor import (
    ANALYSIS_INSTRUCTION, DirectEvidenceReplyV2, EvidenceParameterReply, EvidenceParameterReplyV2, ParameterReply, performance_instruction,
)
from edgellm.explorer.map_elites import with_parent
from edgellm.explorer.search import fit_advisor_prompt, fit_ranked_prompt


def benchmark_scope(lock_path):
    """Project the pinned benchmark and development workloads without confirmation data."""
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    profiles = {name: profile for name, profile in lock["experiment"]["profiles"].items()
                if profile["contributes_to_comparison"] or profile["contributes_to_quality"]}
    provenance = lock["provenance"]
    workloads = {"default": provenance["dataset"], **provenance.get("workloads", {})}
    fields = ("source", "revision", "split", "fingerprint", "source_mode")
    runtimes = {}
    for key, runtime in lock["experiment"]["runtimes"].items():
        settings = runtime["settings"]
        models = {name: {field: model[field] for field in ("model_id", "revision", "quantization")}
                  for name, model in settings.get("models", {}).items()}
        runtimes[key] = {"runtime_revision": settings.get("revision"), "target_models": models}
        if draft := settings.get("draft_model"):
            runtimes[key]["draft_model"] = {field: draft[field] for field in ("model_id", "revision", "quantization")}
    return {"runtimes": runtimes, "profiles": {
        name: {"workload": {field: workloads[profile["workload"]][field] for field in fields
                            if field in workloads[profile["workload"]]},
               "repeats": profile["repeats"], "warmups": profile["warmups"]}
        for name, profile in profiles.items()}}


class LLMGuidedSearch(DirectAnchorPolicy):
    def __init__(self, settings, base):
        super().__init__(settings, base)
        self.direct_only = settings.llm_direct_only
        if self.direct_only and not settings.deterministic_evidence:
            raise ValueError("Direct LLM batches require Evidence V2")
        self.guide = (base / settings.performance_guide).read_text(encoding="utf-8") if settings.performance_guide else None

    def _prompt_diagnostics(self, diagnostics):
        if not self.settings.resource_feedback:
            return diagnostics
        result = deepcopy(diagnostics)
        for request in result.get("requests", ()):
            if request.get("rocprof_clock") != "monotonic":
                request.pop("rocprof_windows", None)
        return result

    def propose_round(self, goal, feedback, candidates, allowed_axes, current_round, limit, log_path, *,
                      previous_round_ids, candidate_rounds):
        start = monotonic()
        history = self.measured(feedback, candidate_rounds)
        parents = {f"parent-{i}": trial for i, trial in enumerate(history, 1)}
        tags = {trial.candidate_id: tag for tag, trial in parents.items()}
        base_payload = self._round_payload(
            goal, feedback, allowed_axes, current_round, limit, previous_round_ids, candidate_rounds, tags,
        )
        for trial in base_payload["measured_candidates"]:
            trial["parent"] = tags[trial["candidate_id"]]
        base_payload["legal_pool_size"] = len(candidates)
        if "runtime" in allowed_axes:
            # Only expose complete, still available CPU extensions for this experiment.
            rows = [c.proposal.parameters for c in candidates if c.proposal.parameters["backend"] == "cpu"]
            base_payload["available_cpu_rows"] = [
                {key: row[key] for key in allowed_axes} for row in rows
            ]
        base_payload["constraints"] = ["ubatch_size <= batch_size", "quantized KV requires Flash Attention"]
        if "available_cpu_rows" in base_payload:
            base_payload["constraints"].append(
                "CPU changes must produce an exact available_cpu_rows entry. For non-llama CPU rows "
                "batch, ubatch, KV, flash and GPU layer settings are inactive placeholders. "
                "ROCm requires llama_cpp and its original non-BF16 quantizations.")
        instruction = (
            "Generate new configurations by changing parameters on a measured parent. "
            "Reply with proposals, each with parent (the short parent tag), changes (JSON object), and rationale. "
            "Use only keys and exact scalar values from allowed_axes. Use the measured TPS, pass rates and "
            "trace summaries to propose improvements. Do not change fixed settings. "
            "Provide up to max_proposals different configurations. Include only changed parameters."
        ) + ANALYSIS_INSTRUCTION
        detailed = self.guide is not None
        v2 = self.settings.deterministic_evidence
        if v2 and not detailed:
            raise ValueError("Deterministic evidence requires a versioned performance guide")
        schema = EvidenceParameterReplyV2 if v2 else EvidenceParameterReply if detailed else ParameterReply
        if self.direct_only:
            schema = DirectEvidenceReplyV2
            base_payload["proposal_mode"] = "direct_only"
        legal = {item.candidate_id: item for item in candidates if item.supported}
        by_id = {trial.candidate_id: trial for trial in history}
        ranked = []
        recent = list(candidate_rounds)
        if self.settings.ranked_context:
            instruction += (
                "Respect hard constraints. Prefer high-quality measured parents and use lower-quality evidence "
                "to identify regressions. Treat missing package measurements as unknown. "
                "Do not repeat any configuration already evaluated, including duplicate_results."
            )
            feasible = rank_feasible(history, goal) if not v2 else []
            scores = {}
            if weights := goal.weighted_ranking:
                instruction += (
                    " Maximize the configured weighted score out of 100 among candidates that meet hard constraints. "
                    "Pass rate is already a fraction. Normalize TPOT, TTFT and energy as clamp(1 - value / scale, 0, 1). "
                    "Use energy only when comparable across the eligible cohort, otherwise rescale the remaining weights. "
                    "Use the archived scores as evidence, and propose changes likely to raise the weighted score."
                )
                scores = weighted_scores(feasible, weights) if not v2 else {}
                base_payload["ranking"] = {"mode": "weighted", **weights.model_dump(mode="json")}
            else:
                instruction += (
                    " Prefer improving development pass count first. Among equal pass counts minimize decode TPOT. "
                    "Within the configured TPOT tie band prefer lower comparable package joules per 100 output tokens."
                )
                base_payload["ranking"] = {"best_first": goal.tpot_tie_ms is not None,
                                           "energy_tiebreak": PACKAGE_ENERGY}
            required = scoring_metrics(goal)
            comparable = [trial for trial in history if all(metric in trial.metrics for metric in required)]
            if v2:
                summary = decision_summary(history, goal, tags)
                base_payload["decision_summary"] = summary
                ranked = [row["candidate_id"] for row in summary["ranking"]]
                scores = {row["candidate_id"]: row["weighted_score"] for row in summary["ranking"]}
            else:
                ordered = feasible + [trial for trial in rank_trials(comparable, goal) if trial not in feasible]
                ranked = [trial.candidate_id for trial in ordered]
            for detail in base_payload["measured_candidates"]:
                trial = by_id[detail["candidate_id"]]
                detail["quality"] = trial.quality
                detail["metrics"] = trial.metrics
                detail["diagnostics"] = self._prompt_diagnostics(trial.diagnostics)
                if goal.weighted_ranking is not None:
                    detail["weighted_score"] = scores.get(trial.candidate_id)
        if self.settings.resource_feedback:
            instruction += (
                " Never repeat a change in measured_single_axis_changes for the selected parent. "
                "Use verified_resources when available. When a measured resource signal informs a change, "
                "start the rationale with its metric and value, then explain the change and its trade-offs. "
                "Kernel durations are capture-local; do not infer request phase timing. "
                "CPU counters and RSS/PSS have distinct process scopes. Unknown values are not zeros."
            )
            measured_ids = set(candidate_rounds)
            base_payload["measured_single_axis_changes"] = {
                tag: {axis: tried for axis, values in allowed_axes.items()
                      if (tried := [value for value in values if value != trial.parameters.get(axis)
                                     and f"c-{fingerprint({**trial.parameters, axis: value})}" in measured_ids])}
                for tag, trial in parents.items()
            }
            for detail in base_payload["measured_candidates"]:
                trial = by_id[detail["candidate_id"]]
                resources = feedback_resources(log_path.parent.parent / "runs", trial, detailed=detailed)
                if resources:
                    detail["verified_resources"] = resources
        if detailed:
            base_payload["pair_evidence"] = list(single_axis_pairs(history, tags, include_provenance=v2))[-12:]
            base_payload["fixed_parameters"] = {key: value for key, value in history[0].parameters.items()
                                                if key not in allowed_axes} if history else {}
            lock_path = log_path.parent.parent / "experiment.yaml"
            if v2 and lock_path.is_file():
                base_payload["benchmark_scope"] = benchmark_scope(lock_path)
            for detail in base_payload["measured_candidates"]:
                detail["evidence"] = parent_evidence(detail, trial=by_id[detail["candidate_id"]] if v2 else None)
            guide = self.guide
            if self.direct_only:
                guide += ("\nPropose the entire next batch directly. No automatic expansion will occur. "
                          "Aim for max_proposals distinct, evidence-grounded proposals when justified. "
                          "A smaller batch is allowed.")
                if "available_cpu_rows" in base_payload:
                    guide += (" For this experiment runtime and backend are searchable together under the "
                              "submitted constraints. Only fixed_parameters are locked among configuration axes.")
            instruction = performance_instruction(guide, require_evidence_refs=True, id_only=v2, response_model=schema)
        proposals, events, errors, requests = [], [], [], []
        used, duplicates = set(), {}

        for attempt in range(self.settings.max_duplicate_retries + 1):
            if len(proposals) >= limit or not parents:
                break
            payload = deepcopy(base_payload)
            payload["max_proposals"] = limit - len(proposals)
            payload["prior_attempts"] = events.copy()
            if v2:
                scope = {"experiment_id": feedback.experiment_id, "branch": "llm_guided_search",
                         "round": current_round, "attempt": attempt}
                payload["evidence_scope"] = scope
            if self.settings.ranked_context:
                payload["duplicate_results"] = list(duplicates.values())
            if (v2 or self.settings.resource_feedback) and events:
                payload["rejected_proposals"] = [
                    {key: event[key] for key in ("parent", "changes", "reason", "rejection_scope", "candidate_id")
                     if key in event}
                    for event in events if not event["accepted"]
                ]
            attempt_instruction = instruction
            if payload.get("rejected_proposals"):
                attempt_instruction = (
                    "Use rejected_proposals to correct the specific error. A rejected proposal does not ban a scalar value. "
                    "Use duplicate_results to avoid repeating measured full configurations. " + instruction
                )
            budget = {}
            attempt_log = log_path if attempt == 0 else log_path.with_name(f"{log_path.stem}-retry-{attempt}.log")
            request = {"feedback": payload, "instruction": attempt_instruction, "prompt_budget": budget, "log": attempt_log.name}
            if detailed:
                version = self.guide.partition("\n")[0].removeprefix("# Advisor Performance Guide v")
                request.update(guide_version=version, guide_sha256=sha256(self.guide.encode()).hexdigest(),
                               response_schema="performance-evidence-v2" if v2 else "performance-evidence-v1",
                               advisor_model=self.advisor.model.model_dump(mode="json"),
                               sampling={"temperature": 0, "seed": self.advisor.runtime.spec.seed})
            if self.direct_only:
                request["response_schema"] = "performance-evidence-v2-direct"
                request["response_schema_json"] = schema.model_json_schema()
            requests.append(request)
            try:
                def render(count, cap):
                    if self.settings.ranked_context:
                        prompt = fit_ranked_prompt(attempt_instruction, payload, count, cap, budget, ranked=ranked, recent=recent)
                    else:
                        prompt = fit_advisor_prompt(attempt_instruction, payload, count, cap, budget)
                    if self.settings.resource_feedback:
                        request["submitted_prompt_sha256"] = sha256(prompt.encode()).hexdigest()
                    if detailed:
                        request["f0_sha256"] = sha256(prompt.rsplit("\n", 1)[-1].encode()).hexdigest()
                    return prompt

                reply = self.advisor.propose(render, attempt_log, response_model=schema)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as error:
                errors.append(f"{type(error).__name__}: {error}")
                continue
            finally:
                request["completions"] = self.advisor.completions
                if self.advisor.launch_receipt is not None:
                    request["advisor_launch"] = self.advisor.launch_receipt
            request["reply"] = reply.model_dump(mode="json")
            for suggestion in reply.proposals:
                parent = parents.get(suggestion.parent)
                changes = suggestion.changes
                event = {**suggestion.model_dump(mode="json"), "source": "llm_guided_search", "accepted": False}
                if v2:
                    completion = next(record for record in reversed(request["completions"]) if "parsed_response" in record)
                    resolution_error, resolved = resolve_evidence(
                        suggestion, payload, submitted_hash=completion["submitted_prompt_sha256"],
                        f0_hash=request["f0_sha256"], scope=scope,
                        known_parents={tag: trial.candidate_id for tag, trial in parents.items()},
                    )
                    if completion["submitted_payload_sha256"] != request["f0_sha256"]:
                        resolution_error, resolved = "submitted_payload_mismatch", []
                    event.update(resolved_evidence=resolved, evidence_validation=resolution_error or "resolved",
                                 request_attempt=attempt, request_sha256=completion["submitted_prompt_sha256"])
                if parent is None:
                    event.update(reason="unknown_parent", rejection_scope="parent_reference")
                elif v2 and parent.candidate_id not in ranked:
                    event.update(reason="parent_not_feasible", rejection_scope="parent_reference")
                elif not changes or any(not any(type(value) is type(allowed) and value == allowed
                                                for allowed in allowed_axes.get(name, ()))
                                        for name, value in changes.items()):
                    event.update(reason="invalid_axis_or_value", rejection_scope="parameter_selection")
                else:
                    key = f"c-{fingerprint({**parent.parameters, **changes})}"
                    event.update(parent_candidate_id=parent.candidate_id, candidate_id=key)
                    if self.settings.ranked_context and key in by_id:
                        previous = by_id[key]
                        event.update(reason="already_measured", rejection_scope="full_configuration")
                        duplicates[key] = {"candidate_id": key, "parameters": previous.parameters,
                                           "metrics": previous.metrics, "diagnostics": self._prompt_diagnostics(previous.diagnostics),
                                           "run_ids": previous.run_ids}
                    elif key in used:
                        event.update(reason="already_proposed", rejection_scope="full_configuration")
                    elif key not in legal:
                        event.update(reason="not_in_current_legal_pool", rejection_scope="full_configuration")
                    elif detailed and any(parent.parameters.get(name) == value for name, value in changes.items()):
                        event.update(reason="unchanged_parameter", rejection_scope="parent_change")
                    elif v2 and resolution_error:
                        event.update(reason=resolution_error, rejection_scope="evidence_reference")
                    elif detailed and not v2 and (error := evidence_error(suggestion, payload)):
                        event.update(reason=error, rejection_scope="evidence_reference")
                    elif len(proposals) >= limit:
                        event.update(reason="limit", rejection_scope="round_budget")
                    else:
                        proposal = with_parent(legal[key], parent.candidate_id).proposal
                        proposals.append(proposal.model_copy(update={"rationale": suggestion.rationale}))
                        used.add(key)
                        event["accepted"] = True
                events.append(event)
        if self.advisor.active:
            raise RuntimeError("Advisor process remained active after proposal generation")
        return {
            "feedback": base_payload, "source": "llm_guided_search", "advisor_pid": self.advisor.pid,
            "advisor_stopped": True, "rejected": errors + [event["reason"] for event in events if not event["accepted"]],
            "proposal_events": events, "requests": requests, "feedback_elapsed_s": monotonic() - start,
            **({"decided_at": datetime.now(timezone.utc).isoformat()} if detailed else {}),
            **({"retry_attempts": max(0, len(requests) - 1),
                "retry_exhausted": not proposals and len(requests) > self.settings.max_duplicate_retries
                and bool(duplicates)} if self.settings.ranked_context else {}),
        }, tuple(proposals)
