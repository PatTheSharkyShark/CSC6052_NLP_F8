from pathlib import Path

from edgellm.dashboard.evidence import artifact, read_json


def _single_axis(left, right, axis, pair):
    if left["status"] != "COMPLETED" or right["status"] != "COMPLETED":
        return False
    if not left["partition"] or left["partition"] != right["partition"]:
        return False
    before, after = left["parameters"], right["parameters"]
    changed = {key for key in before.keys() | after.keys() if before.get(key) != after.get(key)}
    return changed == {axis} and before[axis] == pair["from"] and after[axis] == pair["to"]


def _clean_stages(record, values):
    calibrated = record["diagnostics"].get("requests", [])
    return {
        key: value for key, value in values.items()
        if not key.endswith("_post_first_token_union_ms") or (
            calibrated and all(row.get("rocprof_clock") == "monotonic" for row in calibrated)
        )
    }


def _run_refs(runs, ids, candidate, profile):
    return [rid for rid in ids if rid in runs and runs[rid]["candidate"] == candidate
            and runs[rid]["profile"] == profile and runs[rid]["status"] == "COMPLETED"
            and not runs[rid]["simulation"]]


def project_impact(root, branches, shared, ref):
    source = root / "configuration_impact_evidence.json"
    archived = read_json(source, {})
    report = root / "configuration_impact_report.md"
    records = archived.get("records", {})
    branch_names = {str(Path(branch["directory"]).relative_to(root)): name
                    for name, branch in branches.items()}
    endpoints = {}
    for key, record in records.items():
        branch = branch_names.get(record["directory"])
        candidate = record["candidate_id"]
        if branch is None or record["policy"] not in {branch, "round0"} or record.get("simulated"):
            continue
        if record["policy"] == "round0" and candidate not in shared:
            continue
        row = branches[branch]["candidates"].get(candidate)
        if row is None or any(row[field] != record[field]
                              for field in ("parameters", "partition", "metrics", "diagnostics", "quality")):
            continue
        if row["signatures"] != record["metric_signatures"]:
            continue
        runs = branches[branch]["runs"]
        energy = record["diagnostics"].get("energy", {})
        endpoints[key] = {
            "branch": branch, "candidate": candidate, "shared": record["policy"] == "round0",
            "run_groups": {
                "Clean benchmark": _run_refs(runs, record["run_ids"], candidate, "benchmark"),
                "Development quality": _run_refs(runs, [record["quality"].get("evidence_run_id")], candidate, "quality"),
                "Package energy": _run_refs(runs, energy.get("evidence_run_ids", []), candidate, "package_energy"),
                "Independent diagnostics": _run_refs(
                    runs, record["diagnostics"].get("evidence_run_ids", []), candidate, "deep_profile"
                ),
            },
        }
    pairs, unavailable = {}, {}
    for axis, rows in archived.get("pairs", {}).items():
        pairs[axis], unavailable[axis] = [], 0
        for pair in rows:
            a, b = pair["configurations"]
            if a not in endpoints or b not in endpoints or not _single_axis(records[a], records[b], axis, pair):
                unavailable[axis] += 1
                continue
            left, right = records[a], records[b]
            delta = {}
            for metric, value in pair["delta"].items():
                signature = left["metric_signatures"].get(metric)
                x, y = left["metrics"].get(metric), right["metrics"].get(metric)
                if signature and signature == right["metric_signatures"].get(metric) and x is not None and y is not None:
                    if round(y - x, 6) == value:
                        delta[metric] = value
            if not delta:
                unavailable[axis] += 1
                continue
            before = _clean_stages(left, pair["stage_from"])
            after = _clean_stages(right, pair["stage_to"])
            stages = {key: [before[key], after[key]] for key in sorted(before.keys() & after.keys())}
            pairs[axis].append({
                "id": pair["id"], "from": pair["from"], "to": pair["to"], "delta": delta,
                "configurations": [a, b], "stages": stages, "repeat_tpot_stdev": pair["repeat_tpot_stdev"],
                "unverified_stages": sorted((pair["stage_from"].keys() & pair["stage_to"].keys()) - stages.keys()),
            })
    interactions = {
        axis: [{**row, "decision": ref(path)} for row in rows
               if all(key in endpoints for key in row["configurations"]) and (path := artifact(root, row["decision"]))]
        for axis, rows in archived.get("interactions", {}).items()
    }
    return {
        "schema_version": 1, "pairs": pairs, "unavailable_pairs": unavailable,
        "endpoints": endpoints, "interactions": interactions,
        "source": ref(source) if archived else None,
        "report": ref(report) if report.is_file() else None,
    }
