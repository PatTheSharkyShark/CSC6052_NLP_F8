from random import Random
from time import monotonic

from edgellm.analysis.pareto import comparable_groups, objective_values
from edgellm.core.planner import fingerprint
from edgellm.explorer.map_elites import MapElitesAdvisor, with_parent


class DirectAnchorPolicy(MapElitesAdvisor):
    def anchor_options(self, remaining, elites, axes):
        return remaining if elites else ()

    def admit_anchor(self, planner, proposal, legal_anchors):
        candidate_id = f"c-{fingerprint(proposal.parameters)}"
        candidate = legal_anchors.get(candidate_id)
        legal = {candidate_id: with_parent(candidate, proposal.parent_candidate_id)} if candidate else {}
        return planner.accept(proposal, legal)

    @staticmethod
    def measured(feedback, candidate_rounds):
        return tuple(trial for trial in feedback.trials if trial.candidate_id in candidate_rounds
                     and trial.status == "COMPLETED" and not trial.missing.get("profiles"))


class HeuristicSearchPolicy(DirectAnchorPolicy):
    def __init__(self, settings, base):
        self.settings = settings

    def propose_round(self, goal, feedback, candidates, allowed_axes, current_round, limit, log_path, *,
                      previous_round_ids, candidate_rounds):
        start = monotonic()
        history = self.measured(feedback, candidate_rounds)
        metrics = tuple(dict.fromkeys(item.metric for item in (*goal.objectives, *goal.constraints)))
        groups = comparable_groups(history, metrics)
        feasible = [
            trial for trials in groups.values() for trial in trials
            if len(groups) == 1 and all(rule.accepts(trial.metrics[rule.metric]) for rule in goal.constraints)
        ]
        parents = sorted(sorted(feasible, key=lambda trial: trial.candidate_id),
                         key=lambda trial: objective_values(trial, goal.objectives), reverse=True)
        available = {candidate.candidate_id: candidate for candidate in candidates if candidate.supported}
        events = []
        proposals = []

        def select(candidate, parent, changes, source):
            proposal = with_parent(candidate, parent.candidate_id).proposal
            proposals.append(proposal.model_copy(update={"rationale": source}))
            events.append({"source": source, "parent": parent.candidate_id, "changes": changes,
                           "candidate_id": candidate.candidate_id, "accepted": True})
            del available[candidate.candidate_id]

        for parent in parents:
            for name, values in allowed_axes.items():
                for value in values:
                    key = f"c-{fingerprint({**parent.parameters, name: value})}"
                    if key in available:
                        select(available[key], parent, {name: value}, "heuristic_neighbor")
                    if len(proposals) == limit:
                        break
                if len(proposals) == limit:
                    break
            if len(proposals) == limit:
                break
        if len(proposals) < limit and history:
            parent = (parents or history)[0]
            remaining = sorted(available)
            Random(self.settings.seed + current_round).shuffle(remaining)
            for key in remaining[:limit - len(proposals)]:
                changes = {name: available[key].proposal.parameters[name] for name in allowed_axes
                           if available[key].proposal.parameters[name] != parent.parameters[name]}
                select(available[key], parent, changes, "heuristic_restart")
        return {
            "feedback": {"round": current_round, "objective": goal.model_dump(mode="json"),
                         "allowed_axes": allowed_axes, "max_proposals": limit,
                         "legal_pool_size": len(candidates), "candidate_rounds": candidate_rounds,
                         "measured_candidates": [trial.model_dump(mode="json") for trial in history]},
            "source": "heuristic_local_search", "advisor_stopped": True, "rejected": [],
            "proposal_events": events, "feedback_elapsed_s": monotonic() - start,
        }, tuple(proposals)
