import subprocess
from copy import deepcopy
from time import monotonic

from edgellm.core.planner import fingerprint
from edgellm.explorer.heuristic import DirectAnchorPolicy
from edgellm.explorer.local_advisor import ParameterReply
from edgellm.explorer.map_elites import with_parent
from edgellm.explorer.search import fit_advisor_prompt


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
        proposals, events, errors, requests = [], [], [], []
        used = set()

        for attempt in range(2):
            if len(proposals) >= limit or not parents:
                break
            payload = deepcopy(base_payload)
            payload["max_proposals"] = limit - len(proposals)
            payload["prior_attempts"] = events.copy()
            budget = {}
            attempt_log = log_path if attempt == 0 else log_path.with_name(log_path.stem + "-retry.log")
            request = {"feedback": payload, "instruction": instruction, "prompt_budget": budget, "log": attempt_log.name}
            requests.append(request)
            try:
                reply = self.advisor.propose(
                    lambda count, cap: fit_advisor_prompt(instruction, payload, count, cap, budget),
                    attempt_log, response_model=ParameterReply,
                )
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
                    if key not in legal or key in used:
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
        }, tuple(proposals)
