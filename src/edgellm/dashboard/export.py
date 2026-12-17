import hashlib
import json
import os
from collections import Counter, defaultdict
from itertools import product
from pathlib import Path
from urllib.parse import quote

import yaml

from edgellm.analysis.resources import process_memory_summary
from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec
from edgellm.dashboard.decision import project_decisions
from edgellm.dashboard.evidence import METRICS, artifact, coverage_ledger, read_json, read_lines
from edgellm.dashboard.impact import project_impact
from edgellm.dashboard.round_graph import project_graph
from edgellm.dashboard.timeline import archived_requests
from edgellm.runtimes.llamacpp import LlamaCppAdapter, LlamaSettings
from edgellm.storage.artifacts import write_atomic

POLICIES = ("llm_guided_search", "heuristic_local_search")
EXECUTION_AXES = ("threads", "batch_size", "ubatch_size", "gpu_layers", "flash_attention")


def _matrix(spec, base, snapshot, recorded):
    adapter = spec.runtimes.get("llama_cpp")
    runtime = None
    if adapter and adapter.name == "llama_cpp":
        settings = LlamaSettings.model_validate({**adapter.settings, "probe_matrix": False})
        runtime = LlamaCppAdapter(settings, base)
    m_axes = [key for key in EXECUTION_AXES if key in spec.matrix]
    n_axes = [key for key in spec.matrix if key not in m_axes]
    rows = list(product(*(spec.matrix[key] for key in m_axes)))
    cols = list(product(*(spec.matrix[key] for key in n_axes)))
    cells, legal = [], []
    for row in rows:
        line = []
        for col in cols:
            p = {**spec.fixed, **dict(zip(m_axes, row)), **dict(zip(n_axes, col))}
            cid = f"c-{fingerprint(p)}"
            excluded = any(all(type(p.get(key)) is type(value) and p.get(key) == value
                               for key, value in rule.items()) for rule in spec.exclude)
            reason = "Excluded by pinned experiment" if excluded else runtime.rejection(p) if runtime else None
            if runtime and not reason:
                legal.append(cid)
            line.append({"id": cid, "legal": False if reason else None, "reason": reason})
        cells.append(line)
    extras = []
    if spec.extra_rows:
        from edgellm.plugins import default_registry
        registry = default_registry()
        adapters = {name: registry.create("runtime", item, base)
                    for name, item in spec.runtimes.items() if name != "llama_cpp"}
        adapters["llama_cpp"] = runtime
        seen = {cell["id"] for line in cells for cell in line}
        for row in spec.extra_rows:
            cid = f"c-{fingerprint(row)}"
            if cid in seen:
                continue
            seen.add(cid)
            reason = adapters[row["runtime"]].rejection(row)
            if any(all(row[k] == v for k, v in rule.items()) for rule in spec.exclude):
                reason = "Excluded by pinned experiment"
            if not reason:
                legal.append(cid)
            extras.append({"id": cid, "parameters": row, "reason": reason, "legal": False if reason else None})
    pinned = snapshot.get("legal_pool_sha256")
    matched = bool(runtime and pinned and snapshot.get("legal_pool_size") == len(legal)
                   and fingerprint(sorted(legal)) == pinned)
    for line in [*cells, extras]:
        for cell in line:
            if matched:
                cell["legal"] = not bool(cell["reason"])
            elif cell["id"] in recorded:
                entry = recorded[cell["id"]]
                cell.update(legal=entry["supported"], reason=entry.get("reason"))
            elif not cell["reason"]:
                cell["reason"] = "Legal pool fingerprint unavailable or unmatched"
    return {"row_axes": m_axes, "column_axes": n_axes, "rows": rows, "columns": cols, "cells": cells,
            "extra_rows": extras, "theoretical": len(rows) * len(cols) + len(extras), "legal_count": len(legal) if matched else None,
            "recorded_legal_count": snapshot.get("legal_pool_size"), "mask_verified": matched,
            "legal_pool_sha256": pinned}


def _locations(root):
    paired = {name: root / name / root.name for name in POLICIES}
    branches = {name: path for name, path in paired.items() if (path / "experiment.yaml").is_file()}
    if branches:
        return branches
    for location in (root, root / "round0" / root.name):
        if (location / "experiment.yaml").is_file():
            return {"archive": location}
    raise ValueError(f"No experiment.yaml found in archive {root}")


def _shared_seeds(root, snapshot, branches):
    if len(branches) < 2 or not snapshot:
        return set()
    if any(read_json(path / "round0_snapshot.json") != snapshot for path in branches.values()):
        return set()
    baseline = root / "round0" / root.name
    seeds = set(snapshot.get("seed_ids", []))
    verified = defaultdict(int)
    for rid, files in snapshot.get("raw_runs", {}).items():
        expected = files.get("manifest.json")
        if not expected:
            return set()
        cid = None
        for location in (baseline, *branches.values()):
            path = location / "runs" / rid / "manifest.json"
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                return set()
            cid = read_json(path)["spec"]["candidate_id"]
        verified[cid] += 1
    return seeds if set(verified) == seeds else set()


def _f0(value):
    # Search evidence may only contain the archived development input.
    if isinstance(value, list):
        return [_f0(item) for item in value
                if not isinstance(item, dict) or item.get("split") not in {"held_out", "held-out", "confirmation"}]
    if isinstance(value, dict):
        return {key: _f0(item) for key, item in value.items()
                if key not in {"held_out", "held-out", "confirmation", "confirmation_metrics", "confirmation_run_ids"}
                and (not isinstance(item, dict) or item.get("split") not in {"held_out", "held-out", "confirmation"})}
    return value


def _branch(path, ref, comparison, spec, *, include_memory=False):
    archive = read_json(path / "analysis/feedback.json", {})
    recorded = {item["candidate_id"]: item
                for file in sorted((path / "candidates").glob("*.json"))
                if (item := read_json(file))}
    trajectory_source = path.parents[1] / "comparison.json" if comparison else path / "analysis/policy_result.json"
    if not comparison:
        comparison = read_json(trajectory_source, {})
    authoritative = {int(row["round"]): row for row in (comparison or {}).get("trajectory", [])}
    stop = read_json(path / "analysis/feedback_stop.json", {})
    incumbents = {item["round"]: item.get("winner_candidate_id") for item in stop.get("rounds", [])}
    seed_ids = read_json(path / "round0_selection.json", [])
    rounds = {}
    candidate_round = dict.fromkeys(seed_ids, 0)
    for file in sorted((path / "advisor_rounds").glob("*.json")):
        if not file.stem.isdecimal():
            continue
        number = int(file.stem)
        archived = read_json(file)
        decision = _f0(archived)
        for request, original in zip(decision.get("requests", []), archived.get("requests", [])):
            request["archived_f0_sha256"] = fingerprint(original.get("feedback", {}))
        for proposal in decision.get("proposals", []):
            candidate_round.setdefault(f"c-{fingerprint(proposal['parameters'])}", number)
        rounds[number] = {"decision": decision, "source": ref(file),
                          "state": "recorded", "f0_sha256": fingerprint(decision.get("feedback", {}))}
    seed_file = path / "round0_selection.json"
    if seed_file.is_file() or not rounds:
        rounds[0] = {"source": ref(seed_file) if seed_file.is_file() else ref(path / "experiment.yaml"),
                     "state": "baseline"}
    runs, by_candidate, observed_parameters = {}, defaultdict(list), {}
    manifests = sorted((path / "runs").glob("*/manifest.json"))
    pending = sorted((path / "runs").glob(".*.pending/run_intent.json"))
    for manifest_file in (*manifests, *pending):
        manifest = read_json(manifest_file)
        run, s = manifest["run_id"], manifest["spec"]
        cid = s["candidate_id"]
        observed_parameters[cid] = s["parameters"]
        running = manifest_file.name == "run_intent.json"
        receipts = {}
        for rel in manifest.get("artifacts", {}).values():
            if (actual := artifact(manifest_file.parent, rel)) and actual.name == "collector.json":
                receipt = read_json(actual, {})
                receipts[actual.parent.name] = {**receipt, "source": ref(actual)}
        runs[run] = {
            "id": run, "candidate": cid, "profile": s["profile"], "repeat": s["repeat"], "warmups": s["warmups"],
            "workload": s.get("workload"), "status": "Pending commit" if running else manifest["status"],
            "error": manifest.get("error"),
            "started_at": manifest["started_at"], "finished_at": manifest["finished_at"],
            "simulation": manifest.get("simulated"), "runtime": manifest.get("runtime"),
            "hardware": manifest.get("hardware"), "dataset": manifest.get("dataset", {}),
            "conditions": manifest.get("start_conditions"), "source": ref(manifest_file), "receipts": receipts,
            "manifest_sha256": hashlib.sha256(manifest_file.read_bytes()).hexdigest(),
            "requests": [] if running else archived_requests(manifest_file.parent, ref),
            "artifacts": {rel: ref(actual) for rel in manifest.get("artifacts", {}).values()
                          if (actual := artifact(manifest_file.parent, rel))},
        }
        by_candidate[cid].append(run)
    outcomes = {item["candidate_id"]: item for item in archive.get("trials", [])}
    evaluations = defaultdict(list)
    for observation in read_lines(path / "analysis/evaluation.jsonl"):
        rid = observation.get("run_id")
        if rid in runs:
            evaluations[rid].append(observation)
    candidates = {}
    for cid in sorted(recorded.keys() | outcomes.keys() | by_candidate.keys()):
        row, item = outcomes.get(cid, {}), recorded.get(cid, {})
        quality = row.get("quality", {})
        kids = sorted(by_candidate[cid], key=lambda key: (runs[key]["started_at"], key))
        source = (path / "candidates" / f"{cid}.json") if item else path / "analysis/feedback.json"
        candidates[cid] = {
            "id": cid, "parameters": row.get("parameters", item.get("proposal", {}).get("parameters",
                                                                                         observed_parameters.get(cid, {}))),
            "round": candidate_round.get(cid), "source": ref(source), "outcome_source": ref(path / "analysis/feedback.json"),
            "status": row.get("status", "PENDING" if not kids else "UNVERIFIED"),
            "valid": row.get("status") == "COMPLETED" and not row.get("missing", {}).get("profiles"),
            "attempted": bool(kids), "metrics": row.get("metrics", {}), "missing": row.get("missing", {}),
            "quality": quality, "runs": kids, "diagnostics": row.get("diagnostics", {}),
            "partition": row.get("partition"), "signatures": row.get("metric_signatures", {}),
            "feasible": row.get("status") == "COMPLETED" and all(
                rule.metric in row.get("metrics", {}) and rule.accepts(row["metrics"][rule.metric])
                for rule in spec.goal.constraints),
            "development_scores": evaluations.get(quality.get("evidence_run_id"), []),
        }
        if include_memory:
            memory = []
            for key in kids:
                if runs[key]["status"] != "COMPLETED" or runs[key]["simulation"]:
                    continue
                source = path / "runs" / key / "traces/native/cpu_trace/process_memory.jsonl"
                if source.is_file():
                    values = process_memory_summary(read_lines(source))
                    memory.append({"source": ref(source), "run": key, "values": values})
            candidates[cid]["process_memory"] = memory
    for number, row in sorted(rounds.items()):
        ids = [cid for cid, candidate in candidates.items() if candidate["round"] == number]
        decision = row.get("decision", {})
        archive_row = authoritative.get(number, {})
        incumbent = archive_row.get("candidate_id", incumbents.get(number))
        row.update(candidates=ids, incumbent=incumbent, incumbent_source=(
            ref(trajectory_source) if number in authoritative
            else ref(path / "analysis/feedback_stop.json") if number in incumbents else None),
            anchors=len(decision.get("advisor_anchors", [])), planned=len(decision.get("proposals", [])),
            attempted=sum(candidates[cid]["attempted"] for cid in ids),
            valid=sum(candidates[cid]["valid"] for cid in ids), trajectory=archive_row)
        if number and ids:
            row["state"] = "complete" if all(candidates[cid]["valid"] for cid in ids) else "partial"
    final = read_json(path / "analysis/recommendations.json", {})
    final["heldout_scores"] = [item for rid in final.get("confirmation_run_ids", []) for item in evaluations[rid]]
    return {"directory": str(path), "candidates": candidates, "runs": runs, "rounds": rounds, "stop": stop,
            "stop_source": ref(path / "analysis/feedback_stop.json") if stop else None,
            "recorded": recorded, "final": final, "final_source": ref(path / "analysis/recommendations.json"),
            "trajectory": list(authoritative.values()), "counts": dict(Counter(row["status"] for row in candidates.values()))}


def _ref(output, path):
    return quote(os.path.relpath(path, output), safe="/-._~")


def _sustained_reports(root, branches, ref):
    reports = {}
    for policy, branch in branches.items():
        runs = []
        for source in sorted((root / "sustained" / policy / "runs").glob("*/sustained_summary.json")):
            summary = read_json(source)
            path = source.with_name("manifest.json")
            run = read_json(path, {})
            spec = run.get("spec", {})
            if (run.get("status") == "COMPLETED" and not run.get("simulated") and spec.get("profile") == "sustained"
                    and not spec.get("contributes_to_comparison") and summary["run_id"] == run["run_id"]
                    and summary.get("duration_s") == 600 and len(summary.get("windows", [])) == 10
                    and spec.get("candidate_id") == branch["final"].get("selected_candidate_id")):
                runs.append({**summary, "source": ref(source), "manifest": ref(path)})
        reports[policy] = runs
    return reports


def _projection(root, output, suite, policy=None):
    from edgellm.dashboard.timeline import representative_windows

    root = root.resolve()
    output = (output or root / "observatory").resolve()
    if output == root or (output.is_relative_to(root) and not output.is_relative_to(root / "observatory")):
        raise ValueError("Exports within the archive must use its observatory directory")
    locations = _locations(root)
    if policy:
        if policy not in locations:
            raise ValueError(f"{root.name} has no {policy} branch")
        locations = {policy: locations[policy]}
    lock_path = next(iter(locations.values())) / "experiment.yaml"
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    spec = ExperimentSpec.model_validate(lock["experiment"])
    base = Path(lock.get("provenance", {}).get("config_base", root))
    snapshot = read_json(root / "round0_snapshot.json", {})
    def ref(path):
        return _ref(output, path)
    report = read_json(root / "comparison.json", {})
    branches = {name: _branch(path, ref, report.get("policies", {}).get(name), spec, include_memory=suite is not None)
                for name, path in locations.items()}
    shared = _shared_seeds(root, snapshot, locations)
    matrix = _matrix(spec, base, snapshot, {cid: item for branch in branches.values()
                                          for cid, item in branch.pop("recorded").items()})
    graph = project_graph(branches, shared)
    protocol = {**lock["experiment"], "source": ref(lock_path)}
    registry = {"schema_version": 1, "metrics": METRICS, "coverage": coverage_ledger(branches)}
    payload = {
        "schema_version": 1, "experiment": spec.experiment_id,
        "archive": root.name, "branches": branches, "shared": sorted(shared), "matrix": matrix,
        "graph": graph, "registry": registry, "protocol": protocol, "archive_lock_sha256": hashlib.sha256(lock_path.read_bytes()).hexdigest(),
        "decisions": project_decisions(branches, spec.goal.weighted_ranking),
        "windows": representative_windows(locations, branches, ref),
        "sustained": _sustained_reports(root, branches, ref),
        "impact": project_impact(root, branches, shared, ref),
        "comparison_source": ref(root / "comparison.json") if report else None,
        "other_archives": {path.name: ref(path / "observatory/dashboard.html")
                           for path in sorted(root.parent.iterdir())
                           if path != root and (path / "observatory/dashboard.html").is_file()},
    }
    if policy:
        workloads = lock["provenance"]["workloads"]
        payload["sample_counts"] = {key: len(value["sample_ids"]) for key, value in workloads.items()
                                    if "sample_ids" in value}
    if suite is not None:
        payload["other_archives"] = {name: ref(path) for name, path in suite["pages"].items()
                                     if path != output / "dashboard.html"}
        payload["matrices"] = {name: ref(path) for name, path in suite.get("matrices", {}).items()}
        for name, branch in branches.items():
            branch["feedback_elapsed_s"] = report.get("policies", {}).get(name, {}).get("feedback_elapsed_s")
        payload["suite"] = []
        for section in suite["sections"]:
            links = section.get("details")
            payload["suite"].append({
                "name": section["name"], "columns": section["columns"], "rows": section["rows"],
                "source": ref(section["source"]),
                "details": [[{"label": item["label"],
                              "href": ref(item["path"]) + ("#" + item["fragment"] if item.get("fragment") else "")}
                             for item in row] for row in links] if links is not None else None,
            })
        if suite.get("cold"):
            payload["cold_archive"] = {**suite["cold"], "manifest": ref(suite["cold"]["manifest"]),
                                       "instructions": ref(suite["cold"]["instructions"])}
    deterministic_impact = output.parent / "configuration_impact_report.md"
    if deterministic_impact.is_file():
        payload["deterministic_impact_report"] = ref(deterministic_impact)
    return payload


def export_dashboard(root: Path, output: Path | None = None, *, suite=None, basic_archive=None):
    output = (output or root / "observatory").resolve()
    if basic_archive is not None:
        if suite is not None or root.resolve() == basic_archive.resolve():
            raise ValueError("Use distinct archives without a suite for separate policy sources")
        payload = {"policy_sources": {
            name: _projection(path, output, None, name)
            for name, path in zip(POLICIES, (root, basic_archive))
        }}
    else:
        payload = _projection(root, output, suite)
    output.mkdir(parents=True, exist_ok=True)
    for name, keys in {
        "index": ("schema_version", "experiment", "archive_lock_sha256", "matrix", "protocol"),
        "summary": ("schema_version", "experiment", "branches", "shared", "sustained"),
        "round_graph": "graph", "evidence_registry": "registry", "configuration_impact": "impact",
    }.items():
        def select(data):
            return data[keys] if isinstance(keys, str) else {key: data[key] for key in keys}

        sources = payload.get("policy_sources")
        content = ({"policy_sources": {key: select(data) for key, data in sources.items()}}
                   if sources else select(payload))
        write_atomic(output / f"{name}.json", json.dumps(content, ensure_ascii=False, separators=(",", ":")))
    templates = Path(__file__).with_name("templates")
    html = (templates / "dashboard.html").read_text()
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    for token, value in (("__STYLE__", (templates / "dashboard.css").read_text()),
                         ("__SCRIPT__", "\n".join((templates / name).read_text() for name in
                                                  ("graph-layout.js", "decision-inspector.js", "dashboard.js"))),
                         ("__DATA__", data)):
        html = html.replace(token, value, 1)
    write_atomic(output / "dashboard.html", html)
    return output / "dashboard.html"


def export_window(root, output, run_id, branch, *, start_ms, duration_ms, request):
    from edgellm.dashboard.timeline import timeline_window

    root = root.resolve()
    output = (output or root / "observatory").resolve()
    if output == root or (output.is_relative_to(root) and not output.is_relative_to(root / "observatory")):
        raise ValueError("Exports within the archive must use its observatory directory")
    locations = _locations(root)
    if branch is not None:
        if branch not in locations:
            raise ValueError(f"Unknown archive policy {branch}")
        locations = {branch: locations[branch]}
    if not run_id.startswith("r-") or not run_id.removeprefix("r-").isalnum():
        raise ValueError("Expected an archived run ID")
    matches = [base for base in locations.values() if (base / "runs" / run_id / "manifest.json").is_file()]
    if len(matches) != 1:
        raise ValueError("Run is missing or shared by multiple policies. Set --branch for shared evidence.")
    base, = matches
    run = base / "runs" / run_id
    analysis = read_json(base / "analysis/feedback.json", {})
    receipt = next((item for row in analysis.get("trials", [])
                    for item in row.get("diagnostics", {}).get("requests", [])
                    if item["run_id"] == run_id and (request is None or item["sample_id"] == request)), None)
    payload = timeline_window(run, receipt, lambda path: _ref(output, path),
                              start_ms=start_ms, duration_ms=duration_ms, request=request)
    output.mkdir(parents=True, exist_ok=True)
    leaf = output / f"window-{run_id}-{fingerprint([request, start_ms, duration_ms])[:8]}.json"
    write_atomic(leaf, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return leaf
