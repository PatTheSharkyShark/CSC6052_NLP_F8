import hashlib
import json
import shutil
import sys
from contextlib import contextmanager
from fcntl import LOCK_EX, flock
from pathlib import Path
from uuid import uuid4

from edgellm.analysis.recommend import PACKAGE_ENERGY, recommend
from edgellm.core.planner import fingerprint
from edgellm.core.schema import ExperimentSpec, FeedbackSummary, PluginSpec
from edgellm.experiment import Experiment
from edgellm.explorer.heuristic import HeuristicSearchPolicy
from edgellm.explorer.map_elites import MapElitesSettings
from edgellm.plugins import default_registry
from edgellm.storage.artifacts import write_atomic


POLICIES = ("llm_guided_search", "heuristic_local_search")


class RoundZeroPolicy(HeuristicSearchPolicy):
    def anchor_options(self, remaining, elites, axes):
        return ()


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _digest(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path, value):
    write_atomic(path, json.dumps(value, indent=2) + "\n")


@contextmanager
def _hardware_lock(directory):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / ".scheduler.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        yield


def _phase_spec(spec, root, name):
    return spec.model_copy(update={
        "results_dir": root / name,
        "search": PluginSpec(name=name, settings=spec.search.settings),
    })


def _protocol_fingerprint(spec):
    return fingerprint(spec.model_dump(mode="json", exclude={"search", "results_dir"}))


def _baseline(spec, root, base, registry, retry_failed):
    seed_spec = _phase_spec(spec, root, "round0")
    # The seed-only experiment keeps the same lock when branch round limits change.
    seed_search = PluginSpec(name="round0", settings={**spec.search.settings, "max_rounds": 1})
    eligible = {name: item for name, item in spec.profiles.items() if item.schedule != "confirmation"}
    workloads = {key: item for key, item in spec.workloads.items()
                 if any(profile.workload == key for profile in eligible.values())}
    seed_spec = seed_spec.model_copy(update={"search": seed_search, "profiles": eligible, "workloads": workloads})
    app = Experiment(seed_spec, base, registry)
    directory, feedback, _ = app.run(retry_failed=retry_failed)
    _, _, store, archive = app.components()
    records = {}
    for manifest in store.index.manifests():
        if manifest.status == "COMPLETED":
            archive.observations(manifest)
            files = [*manifest.artifacts.values(), "manifest.json"]
            records[manifest.run_id] = {
                name: _digest(store.runs_dir / manifest.run_id / name) for name in sorted(set(files))
            }
    seeds = _json(directory / "round0_selection.json")
    expected_seeds = MapElitesSettings.model_validate(seed_search.settings).round0_seed_count
    if (len(seeds) != expected_seeds or set(seeds) != {trial.candidate_id for trial in feedback.trials}
            or any(trial.status != "COMPLETED" or trial.missing.get("profiles") for trial in feedback.trials)):
        raise ValueError(f"Shared Round 0 requires {expected_seeds} verified benchmark and quality results")
    diagnostic = _json(directory / "diagnostic_selection.json")
    expected_traces = sum(profile.repeats for profile in spec.profiles.values() if profile.schedule == "diagnostic")
    diagnostics = {trial.candidate_id: trial.diagnostics.get("repeats", 0) for trial in feedback.trials}
    if any(diagnostics[cid] != expected_traces for cid in diagnostic):
        raise ValueError("Shared Round 0 is missing verified diagnostic repetitions")
    pool = sorted(c.candidate_id for c in app.planner.space() if c.supported)
    snapshot = {
        "experiment_id": spec.experiment_id, "seed_ids": seeds, "diagnostic_ids": diagnostic,
        "legal_pool_size": len(pool), "legal_pool_sha256": fingerprint(pool), "raw_runs": records,
        "configuration_sha256": _protocol_fingerprint(spec),
        "baseline_lock_sha256": _digest(directory / "experiment.yaml"),
    }
    sampling = directory / "round0_sampling.json"
    if sampling.is_file():
        snapshot["sampling"] = _json(sampling)
    path = root / "round0_snapshot.json"
    if path.exists() and _json(path) != snapshot:
        raise ValueError("Shared Round 0 evidence changed after the snapshot was pinned")
    _write_json(path, snapshot)
    return directory, snapshot


def _seed_branch(directory, baseline, snapshot):
    manifest_path = directory / "round0_snapshot.json"
    if manifest_path.exists() and _json(manifest_path) != snapshot:
        raise ValueError(f"Comparison snapshot changed for {directory}")
    runs = directory / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    for run_id, files in snapshot["raw_runs"].items():
        target = runs / run_id
        if not target.exists():
            pending = runs / f".{run_id}.{uuid4().hex}.copy"
            try:
                shutil.copytree(baseline / "runs" / run_id, pending)
                pending.rename(target)
            finally:
                if pending.exists():
                    shutil.rmtree(pending)
        if any(_digest(target / name) != digest for name, digest in files.items()):
            raise ValueError(f"Invalid shared Round 0 copy for {run_id}")
    for name, key in (("round0_selection.json", "seed_ids"), ("diagnostic_selection.json", "diagnostic_ids")):
        path = directory / name
        if path.exists() and _json(path) != snapshot[key]:
            raise ValueError(f"Pinned {name} differs from shared Round 0")
        _write_json(path, snapshot[key])
    _write_json(manifest_path, snapshot)


def _verify_decision(record, anchors, seen, trials, axes):
    events = record["proposal_events"]
    if record["source"] == "llm_guided_search":
        replay = [proposal for request in record["requests"] for proposal in request.get("reply", {}).get("proposals", ())]
        if len(replay) != len(events) or any(
            proposal != {key: event.get(key) for key in proposal}
            for proposal, event in zip(replay, events)
        ):
            raise ValueError("Archived LLM replies do not reproduce the proposal events")
    admitted = [event["candidate_id"] for event in events if event["accepted"]]
    if admitted != anchors or set(admitted) & seen or len(set(admitted)) != len(admitted):
        raise ValueError("Round anchor provenance does not replay")
    for event in (item for item in events if item["accepted"]):
        parent = event.get("parent_candidate_id", event["parent"])
        changes = event["changes"]
        if parent not in seen or not changes or not changes.keys() <= axes.keys():
            raise ValueError("Archived anchor does not describe a mutation of a measured parent")
        parameters = {**trials[parent].parameters, **changes}
        if f"c-{fingerprint(parameters)}" != event["candidate_id"]:
            raise ValueError("Archived parameter changes do not reproduce the anchor")


def _result(spec, directory, snapshot):
    feedback = FeedbackSummary.model_validate_json((directory / "analysis/feedback.json").read_text())
    trials = {trial.candidate_id: trial for trial in feedback.trials}
    start = set(snapshot["seed_ids"])

    def row(number, seen):
        candidates = tuple(trials[key] for key in seen)
        selection = recommend(candidates, spec.goal, simulated=spec.simulated)
        winner = selection.selected_candidate_id
        best = trials[winner].metrics if winner else {}
        valid = sum(trial.status == "COMPLETED" and not trial.missing.get("profiles") for trial in candidates)
        result = {"round": number, "candidate_id": winner, "evaluated": valid,
                  "tps": best.get("decode_tps"), "pass_rate": best.get("overall_pass_rate")}
        if spec.goal.tpot_tie_ms is not None or spec.goal.weighted_ranking is not None:
            quality = trials[winner].quality if winner else {}
            result.update(tpot_ms=best.get("tpot_ms"), package_energy=best.get(PACKAGE_ENERGY),
                          passed_count=quality.get("passed_count"), eligible_count=quality.get("eligible_count"))
        if spec.goal.weighted_ranking is not None:
            result["weighted_score"] = selection.weighted_score
            result["ttft_ms"] = best.get("ttft_ms")
        return result

    seen = set(start)
    trajectory = [row(0, seen)]
    accepted = proposed = 0
    elapsed = 0.0
    for path in sorted((directory / "advisor_rounds").glob("*.json"), key=lambda item: int(item.stem)):
        record = _json(path)
        ids = [f"c-{fingerprint(item['parameters'])}" for item in record["proposals"]]
        anchors = [f"c-{fingerprint(item['parameters'])}" for item in record.get("advisor_anchors", ())]
        _verify_decision(record, anchors, seen, trials, spec.search_axes)
        if (spec.search.settings.get("llm_direct_only") and directory.parent.name == "llm_guided_search"
                and (record["proposals"] != record["advisor_anchors"] or len(ids) > 9)):
            raise ValueError("Direct LLM replay must match the accepted Advisor proposals")
        if set(ids) & seen or not set(anchors) <= set(ids):
            raise ValueError("Comparison reports a repeated candidate or an unmeasured anchor")
        if ids:
            seen.update(ids)
            trajectory.append(row(int(path.stem), seen))
        accepted += len(anchors)
        proposed += len(record["proposal_events"])
        elapsed += record["feedback_elapsed_s"]
    if seen != trials.keys():
        raise ValueError("Branch archive contains candidates outside its own search history")
    initial, current = trajectory[0], trajectory[-1]
    delta = (current["tps"] / initial["tps"] - 1
             if initial["tps"] and current["tps"] is not None else None)
    final = _json(directory / "analysis/recommendations.json")
    stop = _json(directory / "analysis/feedback_stop.json")["stop_reason"]
    return {
        "best_valid_tps": current["tps"], "dataset_pass_rate": current["pass_rate"],
        "improvement_over_round0": delta, "candidates_evaluated": current["evaluated"],
        "followups_evaluated": current["evaluated"] - initial["evaluated"],
        "accepted_anchors": accepted, "proposed_anchors": proposed, "feedback_elapsed_s": elapsed,
        "trajectory": trajectory, "final": final, "stop_reason": stop,
    }


def _report(root, spec, snapshot):
    if _protocol_fingerprint(spec) != snapshot["configuration_sha256"]:
        raise ValueError("Comparison report configuration differs from shared Round 0")
    results = {name: _result(spec, root / name / spec.experiment_id, snapshot) for name in POLICIES}
    weighted = spec.goal.weighted_ranking is not None
    quality_first = spec.goal.tpot_tie_ms is not None or weighted
    title = "10" if quality_first else "09a"
    lines = [
        f"# {title} · LLM vs. Basic Feedback", "",
        f"Shared Round 0: {len(snapshot['seed_ids'])} seeds · {len(snapshot['raw_runs'])} runs · "
        f"{snapshot['legal_pool_size']:,} legal configurations.", "",
        "| Metric | LLM Feedback | Basic Feedback |", "|---|---:|---:|",
    ]
    metrics = (
        ("Selected Decode TPS (development)" if quality_first else "Best Valid TPS (development)",
         "best_valid_tps", ".2f"),
        ("Dataset Pass Rate (development)", "dataset_pass_rate", ".1%"),
        ("Selected TPS change relative to Round 0" if quality_first else "Improvement over Round 0",
         "improvement_over_round0", "+.1%"),
        ("Candidates Evaluated", "candidates_evaluated", "d"),
        ("Follow-ups Evaluated", "followups_evaluated", "d"),
        ("Feedback Overhead (s)", "feedback_elapsed_s", ".6f"),
        ("Stop Reason", "stop_reason", ""),
    )
    for label, key, fmt in metrics:
        values = [format(result[key], fmt) if result[key] is not None else "—" for result in results.values()]
        lines.append(f"| {label} | " + " | ".join(values) + " |")
    if weighted:
        points = [result["trajectory"][-1]["weighted_score"] for result in results.values()]
        lines.append("| Weighted development score / 100 | "
                     + " | ".join(f"{value:.3f}" if value is not None else "—" for value in points) + " |")
    ratios = []
    for result in results.values():
        numerator, denominator = result["accepted_anchors"], result["proposed_anchors"]
        ratios.append(f"{numerator}/{denominator} ({numerator / denominator:.1%})" if denominator else "—")
    lines.append("| Valid Proposal Rate | " + " | ".join(ratios) + " |")
    tail = " TPOT (ms/token) | Package energy (J/100 tokens) |" if quality_first else ""
    if weighted:
        tail += " TTFT (ms) | Weighted score / 100 |"
    speed_heading = "Selected TPS" if quality_first else "Best valid TPS"
    lines += ["", "## Search trajectory", "",
              f"| Policy | Round | Cumulative evaluated | {speed_heading} | Development pass rate |{tail}",
              "|---|---:|---:|---:|---:|" + ("---:|---:|" if quality_first else "") + ("---:|---:|" if weighted else "")]
    for name, result in results.items():
        for item in result["trajectory"]:
            speed = f"{item['tps']:.2f}" if item["tps"] is not None else "—"
            quality = f"{item['pass_rate']:.1%}" if item["pass_rate"] is not None else "—"
            extended = ""
            if quality_first:
                if item["passed_count"] is not None:
                    quality += f" ({item['passed_count']}/{item['eligible_count']})"
                keys = ("tpot_ms", "package_energy", "ttft_ms", "weighted_score") if weighted else ("tpot_ms", "package_energy")
                extended = " " + " | ".join(f"{item[key]:.3f}" if item[key] is not None else "—" for key in keys) + " |"
            lines.append(f"| {name} | {item['round']} | {item['evaluated']} | {speed} | {quality} |{extended}")
    if quality_first:
        first, second = ({row["evaluated"]: row for row in branch["trajectory"]} for branch in results.values())
        matched = sorted(first.keys() & second.keys())
        lines += ["", "## Matched measurement budget", "",
                  "| Evaluated per strategy | Pass rate LLM / Basic | TPOT LLM / Basic | Package energy LLM / Basic |",
                  "|---:|---:|---:|---:|"]
        for count in matched:
            fields = [" / ".join(format(row[key], fmt) if row[key] is not None else "—"
                                 for row in (first[count], second[count]))
                      for key, fmt in (("pass_rate", ".1%"), ("tpot_ms", ".3f"), ("package_energy", ".3f"))]
            lines.append(f"| {count} | " + " | ".join(fields) + " |")
    lines += ["", "## Independent confirmation", "",
              "| Policy | Status | Decode TPS | Held-out pass rate |",
              "|---|---|---:|---:|"]
    for name, result in results.items():
        final = result["final"]
        metrics = final["confirmation_metrics"]
        speed = f"{metrics['decode_tps']:.2f}" if "decode_tps" in metrics else "—"
        quality = f"{metrics['overall_pass_rate']:.1%}" if "overall_pass_rate" in metrics else "—"
        lines.append(f"| {name} | {final['status']} | {speed} | {quality} |")
    lines.extend(["", "[Shared Round 0 evidence](round0_snapshot.json)"])
    for name in POLICIES:
        lines.append(f"[{name} run log]({name}/{spec.experiment_id}/run.log.md)")
    decision = {
        "shared_round0_sha256": fingerprint(snapshot), "legal_pool_size": snapshot["legal_pool_size"], "policies": results,
    }
    _write_json(root / "comparison.json", decision)
    write_atomic(root / "comparison.md", "\n".join(lines) + "\n")
    return decision


def compare_feedback(config: Path, *, policy=None, report_only=False, retry_failed=False):
    spec = ExperimentSpec.from_file(config)
    base = config.resolve().parent
    results = (base / spec.results_dir).resolve()
    root = results / spec.experiment_id
    if report_only:
        snapshot = _json(root / "round0_snapshot.json")
        report = _report(root, spec, snapshot)
        if spec.search.settings.get("impact_report"):
            from edgellm.analysis.configuration_impact import impact_report
            impact_report(root, spec, base, snapshot, report, replay=True)
        return report
    registry = default_registry()
    registry.register("search", "round0", MapElitesSettings, RoundZeroPolicy)
    with _hardware_lock(results):
        baseline, snapshot = _baseline(spec, root, base, registry, retry_failed)
        for name in (policy,) if policy else POLICIES:
            print(f"09a running {name}", flush=True, file=sys.stderr)
            branch = _phase_spec(spec, root, name)
            directory = branch.results_dir / spec.experiment_id
            _seed_branch(directory, baseline, snapshot)
            app = Experiment(branch, base, registry)
            pool = sorted(c.candidate_id for c in app.planner.space() if c.supported)
            if fingerprint(pool) != snapshot["legal_pool_sha256"]:
                raise ValueError("Comparison branch legal pool differs from Round 0")
            app.run(retry_failed=retry_failed)
        if policy:
            directory = root / policy / spec.experiment_id
            result = _result(spec, directory, snapshot)
            _write_json(directory / "analysis/policy_result.json", result)
            return {"experiment_dir": str(directory), "run_log": str(directory / "run.log.md"), **result}
        report = _report(root, spec, snapshot)
        if spec.search.settings.get("impact_report"):
            from edgellm.analysis.configuration_impact import impact_report
            impact_report(root, spec, base, snapshot, report)
        return report
