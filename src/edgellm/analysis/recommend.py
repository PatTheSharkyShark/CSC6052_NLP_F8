from edgellm.analysis.pareto import comparable_groups, objective_values
from edgellm.core.schema import Recommendation, ResearchGoal, TrialSummary


PACKAGE_ENERGY = "package_j_per_100_tokens"


def rank_feasible(trials, goal):
    required = tuple(dict.fromkeys(
        [item.metric for item in goal.objectives] + [item.metric for item in goal.constraints]
    ))
    groups = comparable_groups(trials, required)
    if len(groups) != 1:
        return []
    candidates, = groups.values()
    return rank_trials(
        [candidate for candidate in candidates
         if all(rule.accepts(candidate.metrics[rule.metric]) for rule in goal.constraints)], goal,
    )


def rank_trials(trials, goal):
    ordered = sorted(
        sorted(trials, key=lambda candidate: candidate.candidate_id),
        key=lambda candidate: objective_values(candidate, goal.objectives),
        reverse=True,
    )
    if goal.tpot_tie_ms is None:
        return ordered
    ranked = []
    while ordered:
        best = ordered[0].metrics
        end = next(
            (i for i, candidate in enumerate(ordered)
             if candidate.metrics["overall_pass_rate"] != best["overall_pass_rate"]
             or candidate.metrics["tpot_ms"] > best["tpot_ms"] + goal.tpot_tie_ms),
            len(ordered),
        )
        band, ordered = ordered[:end], ordered[end:]
        signatures = {candidate.metric_signatures.get(PACKAGE_ENERGY) for candidate in band}
        if len(signatures) == 1 and None not in signatures and all(PACKAGE_ENERGY in c.metrics for c in band):
            band.sort(key=lambda candidate: candidate.metrics[PACKAGE_ENERGY])
        ranked.extend(band)
    return ranked


def recommend(
    trials: tuple[TrialSummary, ...], goal: ResearchGoal, *, simulated: bool,
) -> Recommendation:
    ranked = rank_feasible(tuple(trial for trial in trials if trial.simulated == simulated), goal)
    if not ranked:
        return Recommendation(status="NO_FEASIBLE_MEASURED_CANDIDATE", goal=goal)
    best = ranked[0]
    return Recommendation(
        status="SIMULATED_SELECTION" if simulated else "SELECTED",
        selected_candidate_id=best.candidate_id, evidence_run_ids=best.run_ids, goal=goal,
    )
