import math
from collections import defaultdict

COMPONENTS = (
    ("overall_pass_rate", "pass_rate_weight", None),
    ("tpot_ms", "tpot_weight", "tpot_scale_ms"),
    ("ttft_ms", "ttft_weight", "ttft_scale_ms"),
    ("package_j_per_100_tokens", "energy_weight", "energy_scale_j_per_100_tokens"),
)


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def score_components(total, metrics, weights):
    """Explain a recorded subtotal basis only if it reconciles to its archived total."""
    if not _number(total) or not weights:
        return None
    alternatives = []
    for use_energy in (False, True) if weights.energy_weight else (False,):
        parts = {}
        for name, weight_field, scale_field in COMPONENTS:
            weight = getattr(weights, weight_field)
            if name == "package_j_per_100_tokens" and not use_energy:
                weight = 0
            value = metrics.get(name)
            if weight and not _number(value):
                break
            normalized = 0
            if weight:
                normalized = max(0, min(1, 1 - value / getattr(weights, scale_field))) if scale_field else value
            parts[name] = (weight, normalized)
        if len(parts) != len(COMPONENTS):
            continue
        denominator = sum(weight for weight, _ in parts.values())
        points = {name: {"weight": weight / denominator, "points": 100 * weight * value / denominator}
                  for name, (weight, value) in parts.items()}
        if math.isclose(total, sum(part["points"] for part in points.values()), rel_tol=0, abs_tol=1e-6):
            alternatives.append(points)
    return alternatives[0] if len(alternatives) == 1 else None


def _reply_attempts(decision):
    """Map exact ordered response proposals to policy events when archived fields agree."""
    ordered = [(index, proposal) for index, request in enumerate(decision.get("requests", ()))
               for proposal in (request.get("reply") or {}).get("proposals", ())]
    events = [event for event in decision.get("proposal_events", ()) if event.get("source") == "llm_guided_search"]

    def key(proposal):
        return tuple(proposal.get(name) for name in ("parent", "changes", "rationale"))

    if [key(proposal) for _, proposal in ordered] != [key(event) for event in events]:
        return {}
    matches = iter(ordered)
    return {index: next(matches)[0] for index, event in enumerate(decision.get("proposal_events", ()))
            if event.get("source") == "llm_guided_search"}


def project_decisions(branches, weights):
    result = {}
    for policy, branch in branches.items():
        scores = defaultdict(list)
        attempts = {}

        def record(candidate, total, metrics, kind, number, source):
            if candidate in branch["candidates"] and _number(total):
                scores[candidate].append({"total": total, "round": number, "kind": kind, "source": source,
                                          "components": score_components(total, metrics, weights)})

        for number, row in sorted(branch["rounds"].items()):
            decision = row.get("decision", {})
            attempts[number] = _reply_attempts(decision)
            for item in decision.get("feedback", {}).get("measured_candidates", ()):
                record(item.get("candidate_id"), item.get("weighted_score"), item.get("metrics", {}),
                       "feedback", number, row["source"])
            trajectory = row["trajectory"]
            metrics = {"overall_pass_rate": trajectory.get("pass_rate"), "tpot_ms": trajectory.get("tpot_ms"),
                       "ttft_ms": trajectory.get("ttft_ms"), "package_j_per_100_tokens": trajectory.get("package_energy")}
            record(trajectory.get("candidate_id"), trajectory.get("weighted_score"), metrics, "round",
                   number, row["incumbent_source"])
        final = branch["final"]
        candidate = final.get("selected_candidate_id")
        metrics = branch["candidates"].get(candidate, {}).get("metrics", {})
        record(candidate, final.get("weighted_score"), metrics, "final", None, branch["final_source"])
        result[policy] = {"scores": dict(scores), "reply_attempts": attempts}
    return result
