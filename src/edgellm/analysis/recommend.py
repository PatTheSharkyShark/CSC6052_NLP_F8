from edgellm.analysis.pareto import comparable_groups, objective_values
from edgellm.core.schema import Recommendation, ResearchGoal, TrialSummary


def recommend(
    trials: tuple[TrialSummary, ...], goal: ResearchGoal, *, simulated: bool,
) -> Recommendation:
    required = tuple(dict.fromkeys(
        [item.metric for item in goal.objectives] + [item.metric for item in goal.constraints]
    ))
    groups = comparable_groups(tuple(trial for trial in trials if trial.simulated == simulated), required)
    if len(groups) != 1:
        return Recommendation(status="NO_FEASIBLE_MEASURED_CANDIDATE", goal=goal)
    candidates, = groups.values()
    feasible = [
        candidate for candidate in candidates
        if all(rule.accepts(candidate.metrics[rule.metric]) for rule in goal.constraints)
    ]
    if not feasible:
        return Recommendation(status="NO_FEASIBLE_MEASURED_CANDIDATE", goal=goal)
    best = max(
        sorted(feasible, key=lambda candidate: candidate.candidate_id),
        key=lambda candidate: objective_values(candidate, goal.objectives),
    )
    return Recommendation(
        status="SIMULATED_SELECTION" if simulated else "SELECTED",
        selected_candidate_id=best.candidate_id, evidence_run_ids=best.run_ids, goal=goal,
    )
