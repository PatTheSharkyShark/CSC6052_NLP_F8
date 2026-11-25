from edgellm.analysis.pareto import comparable_groups, objective_values
from edgellm.core.schema import Recommendation, ResearchGoal, TrialSummary


PACKAGE_ENERGY = "package_j_per_100_tokens"


def scoring_metrics(goal):
    metrics = [item.metric for item in goal.objectives]
    if goal.weighted_ranking and goal.weighted_ranking.ttft_weight:
        metrics.append("ttft_ms")
    return tuple(dict.fromkeys(metrics))


def feasible_trials(trials, goal):
    required = tuple(dict.fromkeys((*scoring_metrics(goal), *(item.metric for item in goal.constraints))))
    groups = comparable_groups(trials, required)
    if len(groups) != 1:
        return []
    candidates, = groups.values()
    return [candidate for candidate in candidates
            if all(rule.accepts(candidate.metrics[rule.metric]) for rule in goal.constraints)]


def rank_feasible(trials, goal):
    return rank_trials(feasible_trials(trials, goal), goal)


def weighted_scores(trials, weights):
    signatures = {candidate.metric_signatures.get(PACKAGE_ENERGY) for candidate in trials}
    compare_energy = (len(signatures) == 1 and None not in signatures
                      and all(PACKAGE_ENERGY in candidate.metrics for candidate in trials))
    energy_weight = weights.energy_weight if compare_energy else 0
    total_weight = weights.pass_rate_weight + weights.tpot_weight + weights.ttft_weight + energy_weight

    def cost_score(value, scale):
        return max(0, min(1, 1 - value / scale))

    scores = {}
    for candidate in trials:
        metrics = candidate.metrics
        score = weights.pass_rate_weight * metrics["overall_pass_rate"]
        score += weights.tpot_weight * cost_score(metrics["tpot_ms"], weights.tpot_scale_ms)
        if weights.ttft_weight:
            score += weights.ttft_weight * cost_score(metrics["ttft_ms"], weights.ttft_scale_ms)
        if energy_weight:
            score += energy_weight * cost_score(metrics[PACKAGE_ENERGY], weights.energy_scale_j_per_100_tokens)
        scores[candidate.candidate_id] = 100 * score / total_weight
    return scores


def rank_trials(trials, goal):
    if weights := goal.weighted_ranking:
        scores = weighted_scores(trials, weights)
        return sorted(trials, key=lambda candidate: (
            -scores[candidate.candidate_id], -candidate.metrics["overall_pass_rate"],
            candidate.metrics["tpot_ms"], candidate.candidate_id,
        ))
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
    eligible = feasible_trials(tuple(trial for trial in trials if trial.simulated == simulated), goal)
    ranked = rank_trials(eligible, goal)
    if not ranked:
        return Recommendation(status="NO_FEASIBLE_MEASURED_CANDIDATE", goal=goal)
    best = ranked[0]
    scores = weighted_scores(eligible, goal.weighted_ranking) if goal.weighted_ranking else {}
    return Recommendation(
        status="SIMULATED_SELECTION" if simulated else "SELECTED",
        selected_candidate_id=best.candidate_id, evidence_run_ids=best.run_ids, goal=goal,
        weighted_score=scores.get(best.candidate_id),
    )
