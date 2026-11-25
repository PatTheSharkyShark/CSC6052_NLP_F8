import subprocess
from copy import deepcopy
from time import monotonic

from edgellm.analysis.recommend import PACKAGE_ENERGY, rank_feasible, rank_trials, scoring_metrics, weighted_scores
from edgellm.core.planner import fingerprint
from edgellm.explorer.heuristic import DirectAnchorPolicy
from edgellm.explorer.local_advisor import ParameterReply
from edgellm.explorer.map_elites import with_parent
from edgellm.explorer.search import fit_advisor_prompt, fit_ranked_prompt


class LLMGuidedSearch(DirectAnchorPolicy):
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
        base_payload["constraints"] = ["ubatch_size <= batch_size", "quantized KV requires Flash Attention"]
        instruction = (
            "Generate new configurations by changing parameters on a measured parent. "
            "Reply with proposals, each with parent (the short parent tag), changes (JSON object), and rationale. "
            "Use only keys and exact scalar values from allowed_axes. Use the measured TPS, pass rates and "
            "trace summaries to propose improvements. Do not change fixed settings. "
            "Provide up to max_proposals different configurations. Include only changed parameters."
        )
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
            feasible = rank_feasible(history, goal)
            scores = {}
            if weights := goal.weighted_ranking:
                instruction += (
                    " Maximize the configured weighted score out of 100 among candidates that meet hard constraints. "
                    "Pass rate is already a fraction. Normalize TPOT, TTFT and energy as clamp(1 - value / scale, 0, 1). "
                    "Use energy only when comparable across the eligible cohort, otherwise rescale the remaining weights. "
                    "Use the archived scores as evidence, and propose changes likely to raise the weighted score."
                )
                scores = weighted_scores(feasible, weights)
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
            ordered = feasible + [trial for trial in rank_trials(comparable, goal) if trial not in feasible]
            ranked = [trial.candidate_id for trial in ordered]
            for detail in base_payload["measured_candidates"]:
                trial = by_id[detail["candidate_id"]]
                detail["quality"] = trial.quality
                detail["metrics"] = trial.metrics
                detail["diagnostics"] = trial.diagnostics
                if goal.weighted_ranking is not None:
                    detail["weighted_score"] = scores.get(trial.candidate_id)
        proposals, events, errors, requests = [], [], [], []
        used, duplicates = set(), {}

        for attempt in range(self.settings.max_duplicate_retries + 1):
            if len(proposals) >= limit or not parents:
                break
            payload = deepcopy(base_payload)
            payload["max_proposals"] = limit - len(proposals)
            payload["prior_attempts"] = events.copy()
            if self.settings.ranked_context:
                payload["duplicate_results"] = list(duplicates.values())
            budget = {}
            attempt_log = log_path if attempt == 0 else log_path.with_name(f"{log_path.stem}-retry-{attempt}.log")
            request = {"feedback": payload, "instruction": instruction, "prompt_budget": budget, "log": attempt_log.name}
            requests.append(request)
            try:
                def render(count, cap):
                    if self.settings.ranked_context:
                        return fit_ranked_prompt(instruction, payload, count, cap, budget, ranked=ranked, recent=recent)
                    return fit_advisor_prompt(instruction, payload, count, cap, budget)

                reply = self.advisor.propose(render, attempt_log, response_model=ParameterReply)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as error:
                errors.append(f"{type(error).__name__}: {error}")
                continue
            request["reply"] = reply.model_dump(mode="json")
            for suggestion in reply.proposals:
                parent = parents.get(suggestion.parent)
                changes = suggestion.changes
                event = {**suggestion.model_dump(mode="json"), "source": "llm_guided_search", "accepted": False}
                if parent is None:
                    event["reason"] = "unknown_parent"
                elif not changes or any(not any(type(value) is type(allowed) and value == allowed
                                                for allowed in allowed_axes.get(name, ()))
                                        for name, value in changes.items()):
                    event["reason"] = "invalid_axis_or_value"
                else:
                    key = f"c-{fingerprint({**parent.parameters, **changes})}"
                    event.update(parent_candidate_id=parent.candidate_id, candidate_id=key)
                    if self.settings.ranked_context and key in by_id:
                        previous = by_id[key]
                        event["reason"] = "already_measured"
                        duplicates[key] = {"candidate_id": key, "parameters": previous.parameters,
                                           "metrics": previous.metrics, "diagnostics": previous.diagnostics,
                                           "run_ids": previous.run_ids}
                    elif key not in legal or key in used:
                        event["reason"] = "tested_duplicate_or_unsupported"
                    elif len(proposals) >= limit:
                        event["reason"] = "limit"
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
            **({"retry_attempts": max(0, len(requests) - 1),
                "retry_exhausted": not proposals and len(requests) > self.settings.max_duplicate_retries
                and bool(duplicates)} if self.settings.ranked_context else {}),
        }, tuple(proposals)
