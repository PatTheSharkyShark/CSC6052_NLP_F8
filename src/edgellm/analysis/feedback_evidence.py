"""Compact, branch-local evidence for the existing feedback decision."""
from itertools import combinations
from math import isclose

from edgellm.core.planner import fingerprint

METRIC_UNITS = {
    "overall_pass_rate": "fraction", "tpot_ms": "ms/token", "ttft_ms": "ms",
    "decode_tps": "tokens/s", "package_j_per_100_tokens": "J/100 tokens",
}


def single_axis_pairs(history, tags, *, include_provenance=False):
    for left, right in combinations(history, 2):
        if (left.simulated or right.simulated or not left.partition or left.partition != right.partition
                or left.parameters.keys() != right.parameters.keys()
                or any(row.candidate_id != "c-" + fingerprint(row.parameters) for row in (left, right))):
            continue
        changed = [axis for axis in left.parameters if left.parameters[axis] != right.parameters[axis]]
        if len(changed) != 1:
            continue
        axis, = changed
        metrics = {}
        for metric, unit in METRIC_UNITS.items():
            if (not left.metric_signatures.get(metric) or left.metric_signatures[metric] != right.metric_signatures.get(metric)
                    or metric not in left.metrics or metric not in right.metrics):
                continue
            parent, child = left.metrics[metric], right.metrics[metric]
            delta = child - parent
            metrics[metric] = {"parent": parent, "child": child, "delta": delta,
                               "relative_delta": delta / abs(parent) if parent else None, "unit": unit}
            if include_provenance:
                sources = [_metric_run_ids(row, metric) for row in (left, right)]
                metrics[metric].update(signature=left.metric_signatures[metric], run_ids=sources,
                                       run_counts=[len(ids) for ids in sources])
        if metrics:
            yield {"axis": axis, "from": left.parameters[axis], "to": right.parameters[axis],
                   "parents": [tags[left.candidate_id], tags[right.candidate_id]],
                   "candidate_ids": [left.candidate_id, right.candidate_id],
                   "run_ids": [left.run_ids, right.run_ids],
                   "partition": left.partition, "scope": "matched_clean_profiles", "metrics": metrics,
                   "tpot_stdev_ms": [row.metrics.get("tpot_ms_stdev") for row in (left, right)]}


def _metric_run_ids(trial, metric):
    if metric == "overall_pass_rate":
        return [trial.quality["evidence_run_id"]] if trial.quality.get("evidence_run_id") else []
    if metric == "package_j_per_100_tokens":
        return list(trial.diagnostics.get("energy", {}).get("evidence_run_ids", ()))
    return list(trial.run_ids)


def parent_evidence(detail, *, trial=None):
    evidence = {}

    def add(metric, value, unit, scope, source, run_ids=None):
        if value is not None or trial is not None:
            evidence[f"{detail['parent']}/{metric}"] = {
                "value": round(value, 6) if value is not None else None,
                "unit": unit, "scope": scope, "source": source,
            }
            if value is None:
                evidence[f"{detail['parent']}/{metric}"]["status"] = "unavailable"
            if run_ids is not None:
                evidence[f"{detail['parent']}/{metric}"]["run_ids"] = run_ids

    for metric, unit in METRIC_UNITS.items():
        add(metric, detail.get("metrics", {}).get(metric), unit, "clean_profile", detail["candidate_id"],
            _metric_run_ids(trial, metric) if trial is not None else None)
    resources = detail.get("verified_resources", {})
    for index, capture in enumerate(resources.get("kernel_captures", ()), 1):
        for key, unit in (("count", "dispatches"), ("sum_ms", "ms"), ("active_union_ms", "ms")):
            add(f"gpu{index}.{key}", capture.get(key), unit, "capture-local",
                f"{resources['run_id']}/{capture['source']}", [resources["run_id"]] if trial is not None else None)
    for index, cpu in enumerate(resources.get("cpu", ()), 1):
        for key, unit in (("ipc", "instructions/cycle"), ("delivered_core_equivalents", "cores")):
            add(f"cpu{index}.{key}", cpu.get("interval_summary", {}).get(key), unit,
                "attached_process_interior_intervals", f"{resources['run_id']}/{cpu['source']}",
                [resources["run_id"]] if trial is not None else None)
    return evidence


def expose_submitted_pairs(payload):
    """Derive V2 citation permissions from the current fitted set of parent rows."""
    if "evidence_scope" not in payload:
        return
    rows = payload["measured_candidates"]
    parents = {row["candidate_id"]: row for row in rows}
    for row in rows:
        row["evidence"] = {key: record for key, record in row.get("evidence", {}).items()
                           if not key.startswith(f"{row['parent']}/pair.")}

    pairs = [pair for pair in payload.get("pair_evidence", ()) if all(cid in parents for cid in pair["candidate_ids"])]
    payload["pair_evidence"] = pairs
    for pair in pairs:
        left, right = (parents[cid] for cid in pair["candidate_ids"])
        if pair["parents"] != [left["parent"], right["parent"]]:
            continue
        for metric, values in pair["metrics"].items():
            run_ids = values.get("run_ids")
            if not values.get("signature") or not run_ids or len(run_ids) != 2 or not all(run_ids):
                continue
            comparison = {"metric": metric, "axis": pair["axis"], "parents": pair["parents"],
                          "candidate_ids": pair["candidate_ids"], "from": pair["from"], "to": pair["to"],
                          "from_value": values["parent"], "to_value": values["child"],
                          "partition": pair["partition"], "signature": values["signature"], "run_ids": run_ids}
            for owner, other in ((left, right), (right, left)):
                tag = other["parent"].removeprefix("parent-")
                owner["evidence"][f"{owner['parent']}/pair.{tag}.{metric}"] = {
                    "value": values["delta"], "unit": values["unit"], "scope": pair["scope"],
                    "source": "pair_evidence", "comparison": comparison,
                    "run_ids": list(dict.fromkeys(rid for ids in run_ids for rid in ids)),
                }
    for row in rows:
        row["citable_evidence_ids"] = [key for key, item in row["evidence"].items()
                                       if item.get("value") is not None and item.get("status", "available") == "available"]


def evidence_error(suggestion, payload):
    parent = next((row for row in payload["measured_candidates"] if row["parent"] == suggestion.parent), None)
    if parent is None:
        return "parent_evidence_not_submitted"
    for ref in suggestion.evidence_refs:
        item = parent.get("evidence", {}).get(ref.evidence_id)
        if item is None:
            return "unknown_or_wrong_parent_evidence"
        if ref.unit != item["unit"]:
            return "evidence_unit_mismatch"
        if not isclose(ref.value, item["value"], rel_tol=0, abs_tol=1e-6):
            return "evidence_value_mismatch"
    return None


def decision_summary(history, goal, tags):
    """Expose scorer results without ranking or comparing incompatible measurements."""
    from edgellm.analysis.pareto import comparable_groups
    from edgellm.analysis.recommend import PACKAGE_ENERGY, rank_feasible, weighted_scores

    history = tuple(row for row in history if row.status == "COMPLETED"
                    and not row.simulated and not row.missing.get("profiles"))
    ranked = rank_feasible(history, goal)
    scores = weighted_scores(ranked, goal.weighted_ranking) if goal.weighted_ranking else {}

    def candidate(row):
        return {"candidate_id": row.candidate_id, "parent": tags[row.candidate_id],
                "passed_count": row.quality.get("passed_count"), "eligible_count": row.quality.get("eligible_count"),
                "weighted_score": scores.get(row.candidate_id)}

    def leaders(rows):
        result = {}
        for metric, unit in METRIC_UNITS.items():
            groups = comparable_groups(rows, (metric,))
            entries = []
            for group in groups.values():
                direction = -1 if metric in ("overall_pass_rate", "decode_tps") else 1
                row = min(group, key=lambda trial: (direction * trial.metrics[metric], trial.candidate_id))
                value = row.metrics[metric]
                entries.append({**candidate(row), "value": value, "unit": unit,
                                "scope": row.metric_signatures[metric], "partition": row.partition,
                                "count": len(group), "tied": sum(item.metrics[metric] == value for item in group),
                                "evidence_id": f"{tags[row.candidate_id]}/{metric}"})
            result[metric] = entries
        return result

    energy = {row.metric_signatures.get(PACKAGE_ENERGY) for row in ranked}
    include_energy = bool(ranked and len(energy) == 1 and None not in energy
                          and all(PACKAGE_ENERGY in row.metrics for row in ranked))
    return {
        "scope": "all_completed_branch_development_and_shared_seeds_before_fit",
        "completed_count": len(history), "feasible_count": len(ranked),
        "ranking": [{**candidate(row), "rank": rank} for rank, row in enumerate(ranked, 1)],
        "objective_leader_and_current_incumbent": candidate(ranked[0]) if ranked else None,
        "leaders_by_metric": {"completed_by_comparable_group": leaders(history),
                              "feasible_by_comparable_group": leaders(ranked)},
        "weighted_energy_included": bool(goal.weighted_ranking and goal.weighted_ranking.energy_weight and include_energy),
        "tpot_tie_ms": goal.tpot_tie_ms,
    }


def exposed_summary(summary, exposed):
    """Keep full-cohort results self-contained when detailed evidence is omitted."""
    def annotate(row):
        if row is None:
            return None
        if row["candidate_id"] in exposed:
            return {**row, "detail_submitted": True}
        return {**{key: value for key, value in row.items() if key not in ("parent", "evidence_id")},
                "detail_submitted": False}

    return {
        **summary,
        "ranking": [annotate(row) for row in summary["ranking"]],
        "objective_leader_and_current_incumbent": annotate(summary["objective_leader_and_current_incumbent"]),
        "leaders_by_metric": {
            group: {metric: [annotate(row) for row in rows] for metric, rows in metrics.items()}
            for group, metrics in summary["leaders_by_metric"].items()
        },
    }


def resolve_evidence(suggestion, fitted, *, submitted_hash, f0_hash, scope, known_parents):
    """Resolve only evidence owned by this parent in the exact submitted branch attempt."""
    import hashlib
    import json

    data = json.dumps(fitted, ensure_ascii=False, separators=(",", ":")).encode()
    if hashlib.sha256(data).hexdigest() != f0_hash:
        return "stale_f0", []
    if fitted.get("evidence_scope") != scope:
        return "evidence_scope_mismatch", []
    parent = next((row for row in fitted["measured_candidates"] if row["parent"] == suggestion.parent), None)
    if parent is None:
        return "parent_evidence_not_submitted", []
    if known_parents.get(suggestion.parent) != parent["candidate_id"]:
        return "evidence_parent_identity_mismatch", []
    result = []
    for ref in suggestion.evidence_refs:
        if ref.evidence_id.split("/", 1)[0] != suggestion.parent:
            return "wrong_parent_evidence", []
        item = parent.get("evidence", {}).get(ref.evidence_id)
        if item is None:
            return "unknown_or_omitted_evidence", []
        if item.get("value") is None or item.get("status", "available") != "available":
            return "unavailable_evidence", []
        # Older archives are replayable against their original parent evidence maps.
        if "citable_evidence_ids" in parent and ref.evidence_id not in parent["citable_evidence_ids"]:
            return "unknown_or_omitted_evidence", []
        result.append({**item, "evidence_id": ref.evidence_id, "candidate_id": parent["candidate_id"],
                       "availability": "available", "request_sha256": submitted_hash, "f0_sha256": f0_hash,
                       "attempt_scope": scope})
    return None, result
