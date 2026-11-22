from edgellm.core.schema import Objective, TrialSummary


def objective_values(trial: TrialSummary, objectives: tuple[Objective, ...]) -> tuple[float, ...]:
    return tuple(trial.metrics[item.metric] * (1 if item.direction == "max" else -1) for item in objectives)


def comparable_groups(trials: tuple[TrialSummary, ...], metrics: tuple[str, ...]) -> dict:
    groups: dict = {}
    for trial in trials:
        if trial.status != "COMPLETED" or trial.partition is None:
            continue
        if any(metric not in trial.metrics or metric not in trial.metric_signatures for metric in metrics):
            continue
        key = (trial.partition, tuple(trial.metric_signatures[metric] for metric in metrics), trial.simulated)
        groups.setdefault(key, []).append(trial)
    return groups


def frontier(trials: tuple[TrialSummary, ...], objectives: tuple[Objective, ...]) -> tuple[str, ...]:
    result = []
    for group in comparable_groups(trials, tuple(item.metric for item in objectives)).values():
        values = [(trial, objective_values(trial, objectives)) for trial in group]
        for trial, point in values:
            dominated = any(
                all(left >= right for left, right in zip(other, point)) and other != point
                for _, other in values
            )
            if not dominated:
                result.append(trial.candidate_id)
    return tuple(sorted(result))
