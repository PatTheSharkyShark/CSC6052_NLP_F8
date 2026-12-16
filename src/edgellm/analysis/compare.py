import csv
import io
import json
from collections import defaultdict
from dataclasses import replace
from hashlib import sha256
from statistics import mean, median, stdev
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as parquet

from edgellm.analysis.normalize import load_evidence, normalize
from edgellm.analysis.diagnostics import rocprof_evidence, summarize_diagnostics
from edgellm.analysis.energy import package_energy_observations
from edgellm.analysis.pareto import frontier
from edgellm.analysis.recommend import recommend
from edgellm.analysis.run_log import RUN_LOG_FILENAME, render_run_log
from edgellm.analysis.validate import partition, signature, stream_partition, validate_evidence
from edgellm.core.planner import fingerprint
from edgellm.core.schema import FeedbackSummary, NormalizedObservation, TaskScore, TrialSummary
from edgellm.datasets.base import workload_samples
from edgellm.storage.artifacts import write_atomic

OBSERVATION_COLUMNS = pa.schema([
    ("schema_version", pa.string()), ("run_id", pa.string()), ("sample_id", pa.string()),
    ("metric", pa.string()), ("value", pa.float64()), ("unit", pa.string()), ("scope", pa.string()),
    ("domain", pa.string()), ("method", pa.string()), ("source", pa.string()), ("reason", pa.string()),
])
TRIAL_COLUMNS = pa.schema([
    ("candidate_id", pa.string()), ("status", pa.string()), ("partition", pa.string()),
    ("simulated", pa.bool_()), ("run_ids", pa.list_(pa.string())), ("parameters_json", pa.string()),
    ("metrics", pa.map_(pa.string(), pa.float64())), ("missing", pa.map_(pa.string(), pa.string())),
])


def _write_parquet(path, records, schema):
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        parquet.write_table(pa.Table.from_pylist(records, schema=schema), temporary)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class ConfigurationArchive:
    def __init__(self, spec, store, dataset, samples, evaluators, analyzers, *, workloads=None):
        self.spec = spec
        self.store = store
        self.workloads = workloads or {"default": (dataset, samples)}
        self.evaluators = {evaluator.scorer: evaluator for evaluator in evaluators}
        if len(self.evaluators) != len(evaluators):
            raise ValueError("An evaluator is configured more than once for the same scorer")
        scored = {profile.workload for profile in spec.profiles.values() if profile.score_quality}
        if missing := {
            sample.scorer for name in scored if not callable(self.workloads[name][1])
            for sample in workload_samples(self.workloads[name])
        } - self.evaluators.keys():
            raise ValueError(f"No evaluator configured for: {', '.join(sorted(missing))}")
        self.analyzers = analyzers
        self._diagnostics_cache = {}

    def retain(self, directory, manifest):
        """Apply the configured retention to a successful run before its atomic commit."""
        policy = self.spec.dump
        run = manifest.spec
        profile = self.spec.profiles[run.profile]
        artifacts = dict(manifest.artifacts)
        if profile.score_quality and (profile.contributes_to_quality or profile.schedule == "confirmation"):
            dataset, samples = self.workloads[run.workload]
            groups = defaultdict(list)
            ratios = policy.full_ratio_by_task
            for sample in workload_samples((dataset, samples)):
                groups[sample.task if ratios is not None else "all"].append(sample.sample_id)
            retained = {
                sample for group, ids in groups.items()
                for sample in sorted(ids, key=lambda key: fingerprint([dataset.fingerprint, key]))[
                    :round(len(ids) * (ratios.get(group, policy.full_ratio) if ratios is not None else policy.full_ratio))]
            }
            kept = [key for key in dataset.sample_ids if key in retained]
            info = {"type": "full", "full_sample_ids": kept}
            if len(kept) < len(dataset.sample_ids):
                _, _, scores = self.observations(manifest, directory=directory)
                encoded = "".join(score.model_dump_json() + "\n" for score in scores)
                write_atomic(directory / "quality_scores.jsonl", encoded)
                artifacts["quality_scores.jsonl"] = "quality_scores.jsonl"
                for name in ("samples_manifest.jsonl", "outputs.jsonl", "events.jsonl"):
                    path = directory / name
                    kept_rows = [line for line in path.read_text(encoding="utf-8").splitlines()
                                 if (sample_id := json.loads(line).get("sample_id")) is None or sample_id in retained]
                    write_atomic(path, "".join(line + "\n" for line in kept_rows))
                info.update(type="score_only" if not kept else "mixed", other_samples="score_only",
                            scores_sha256=sha256(encoded.encode()).hexdigest())
            return manifest.model_copy(update={"artifacts": artifacts,
                                                "start_conditions": {**manifest.start_conditions, "dump": info}})

        if policy.rocprof_last_only and run.repeat < profile.repeats - 1:
            prefixes = tuple(f"traces/native/{name}/" for name in run.collectors
                             if self.spec.collectors[name].name == "rocprofv3")
            discarded = [name for name in artifacts if name.startswith(prefixes)
                         and not name.endswith("/collector.json")]
            if discarded:
                encoded = json.dumps(rocprof_evidence(directory)) + "\n"
                write_atomic(directory / "rocprof_summary.json", encoded)
                artifacts["rocprof_summary.json"] = "rocprof_summary.json"
                for name in discarded:
                    (directory / artifacts.pop(name)).unlink()
                return manifest.model_copy(update={"artifacts": artifacts, "start_conditions": {
                    **manifest.start_conditions, "dump": {"type": "rocprof_summary", "discarded_raw": discarded,
                                                          "summary_sha256": sha256(encoded.encode()).hexdigest()},
                }})
        return manifest

    def observations(self, manifest, *, directory=None):
        run = manifest.spec
        profile = self.spec.profiles.get(run.profile)
        if profile is None or run.workload != profile.workload:
            raise ValueError("Run does not match a pinned workload")
        snapshot = self.workloads[profile.workload]
        dataset = snapshot[0]
        samples = {sample.sample_id: sample for sample in workload_samples(snapshot)}
        if (run.experiment_id != self.spec.experiment_id or manifest.dataset != dataset
                or manifest.simulated != self.spec.simulated
                or run.candidate_id != f"c-{fingerprint(run.parameters)}"):
            raise ValueError("Run does not match the pinned experiment, dataset, or candidate")
        if (profile is None or run.repeat >= profile.repeats or run.warmups != profile.warmups
                or run.collectors != profile.collectors
                or run.contributes_to_comparison != profile.contributes_to_comparison):
            raise ValueError("Run does not match a slot in the pinned measurement profile")
        evidence = load_evidence(self.store, manifest, directory)
        if "rocprof_summary.json" in manifest.artifacts and (
                sha256((evidence.raw_dir / "rocprof_summary.json").read_bytes()).hexdigest()
                != manifest.start_conditions["dump"]["summary_sha256"]):
            raise ValueError("Invalid compact ROCprof evidence")
        compact = "quality_scores.jsonl" in manifest.artifacts
        if compact:
            dump = manifest.start_conditions["dump"]
            encoded = (evidence.raw_dir / "quality_scores.jsonl").read_bytes()
            if not profile.score_quality or sha256(encoded).hexdigest() != dump["scores_sha256"]:
                raise ValueError("Invalid compact quality evidence")
            scores = [TaskScore.model_validate_json(line) for line in encoded.splitlines()]
            if tuple(score.sample_id for score in scores) != dataset.sample_ids:
                raise ValueError("Compact scores do not cover the pinned workload")
            retained = tuple(dump["full_sample_ids"])
            retained_ids = set(retained)
            if tuple(key for key in dataset.sample_ids if key in retained_ids) != retained:
                raise ValueError("Invalid retained sample IDs")
            reduced = dataset.model_copy(update={"sample_ids": retained})
            validate_evidence(replace(evidence, manifest=manifest.model_copy(update={"dataset": reduced})))
        else:
            validate_evidence(evidence)
            scores = []
        values = [normalize(item) for plugin in self.analyzers for item in plugin.analyze(evidence)]
        values.extend(package_energy_observations(evidence))
        for output in evidence.outputs if profile.score_quality and not compact else ():
            sample = samples[output.sample_id]
            score = self.evaluators[sample.scorer].score(sample, output)
            if score.sample_id != output.sample_id:
                raise ValueError("Evaluator returned a score for the wrong sample")
            scores.append(score)
        for score in scores:
            sample = samples[score.sample_id]
            values.append(NormalizedObservation(
                run_id=manifest.run_id, sample_id=score.sample_id, metric=score.metric,
                value=score.value, unit="ratio", scope="sample", domain=sample.task,
                method=score.method, source=sample.scorer,
            ))
        seen = set()
        for item in values:
            if item.run_id != manifest.run_id or (item.sample_id is not None and item.sample_id not in samples):
                raise ValueError("An observation is associated with the wrong run or sample")
            key = (item.metric, item.sample_id)
            if key in seen:
                raise ValueError(f"Duplicate observation for {key}")
            seen.add(key)
            signature(item)
        if any(a.name == "stream_performance" for a in self.spec.analyzers):
            return stream_partition(evidence, self.spec), values, scores
        return partition(evidence), values, scores

    def _summarize(self, candidate, manifests, observed):
        parameters = candidate.proposal.parameters
        base = {"candidate_id": candidate.candidate_id, "parameters": parameters, "simulated": self.spec.simulated}
        if not candidate.supported:
            return TrialSummary(**base, status="UNSUPPORTED", missing={"candidate": candidate.reason})
        comparison = [run for run in manifests if run.spec.contributes_to_comparison]
        valid = {
            run.spec.repeat: run for run in comparison
            if run.run_id in observed
        }
        profile, = (item for item in self.spec.profiles.values() if item.contributes_to_comparison)
        if len(valid) != profile.repeats:
            status = "INVALID" if any(run.status == "COMPLETED" for run in comparison if run.run_id not in observed) else "FAILED"
            return TrialSummary(
                **base, status=status if comparison else "PENDING",
                run_ids=tuple(run.run_id for run in comparison),
                missing={"comparison": f"{len(valid)}/{profile.repeats} valid repeats"},
            )
        run_ids = tuple(run.run_id for _, run in sorted(valid.items()))
        partitions = {observed[run_id][0] for run_id in run_ids}
        if len(partitions) != 1:
            return TrialSummary(**base, status="INVALID", run_ids=run_ids,
                                missing={"comparison": "Incompatible comparison partitions"})
        data = defaultdict(lambda: defaultdict(list))
        for run_id in run_ids:
            for item in observed[run_id][1]:
                data[item.metric][run_id].append(item)
        metrics, signatures, missing = {}, {}, {}
        required_profiles = {
            (name, index) for name, profile in self.spec.profiles.items() if profile.schedule == "all"
            for index in range(profile.repeats)
        }
        valid_profiles = {(run.spec.profile, run.spec.repeat) for run in manifests if run.run_id in observed}
        if missing_profiles := required_profiles - valid_profiles:
            missing["profiles"] = ", ".join(f"{name}/{repeat}" for name, repeat in sorted(missing_profiles))
        for name, per_run in data.items():
            variants = {signature(item) for items in per_run.values() for item in items}
            if len(variants) != 1 or len(per_run) != len(run_ids):
                missing[name] = "Inconsistent units, measurement method, or repeat coverage"
            elif any(item.value is None for items in per_run.values() for item in items):
                missing[name] = "Measurement unavailable for at least one sample"
            elif any({item.sample_id for item in items} != {item.sample_id for item in next(iter(per_run.values()))}
                     for items in per_run.values()):
                missing[name] = "Inconsistent sample coverage across repeats"
            else:
                values = [mean(item.value for item in items) for items in per_run.values()]
                metrics[name] = median(values) if self.spec.workloads else mean(values)
                if self.spec.workloads and len(values) > 1:
                    metrics[f"{name}_stdev"] = stdev(values)
                signatures[name], = variants
        quality = {}
        for name, profile in self.spec.profiles.items():
            if profile.contributes_to_quality:
                evidence = [run for run in manifests if run.spec.profile == name and run.run_id in observed]
                if evidence:
                    quality = self._quality(evidence[-1], observed[evidence[-1].run_id][2])
                    metrics["overall_pass_rate"] = quality["overall_pass_rate"]
                    signatures["overall_pass_rate"] = (
                        "ratio", "dataset", "quality", f"{quality['split_hash']}:{quality['scorer_hash']}",
                    )
                    for category, value in quality["pass_rates_by_task"].items():
                        metric = f"pass_rate_{category}"
                        metrics[metric] = value
                        signatures[metric] = signatures["overall_pass_rate"]
        diagnostic_runs = [
            run for run in manifests
            if self.spec.profiles[run.spec.profile].schedule == "diagnostic" and run.run_id in observed
        ]
        diagnostic_ids = tuple(run.run_id for run in diagnostic_runs)
        diagnostic_key = (diagnostic_ids, run_ids)
        if diagnostic_key not in self._diagnostics_cache:
            self._diagnostics_cache[diagnostic_key] = summarize_diagnostics(self.store.runs_dir, diagnostic_ids, run_ids)
        diagnostics = self._diagnostics_cache[diagnostic_key].copy()
        if energy_profile := self.spec.profiles.get("package_energy"):
            energy_runs = [run for run in manifests if run.spec.profile == "package_energy" and run.run_id in observed]
            energy_values = defaultdict(list)
            for run in energy_runs:
                for item in observed[run.run_id][1]:
                    if item.domain == "apu_package":
                        energy_values[item.metric].append(item)
            for name, values in energy_values.items():
                variants = {signature(item) for item in values}
                if (len(energy_runs) == energy_profile.repeats and len(variants) == 1
                        and all(item.value is not None for item in values)):
                    metrics[name] = median(item.value for item in values)
                    signatures[name], = variants
                else:
                    missing[name] = next((item.reason for item in values if item.reason),
                                         "Incomplete or incompatible package-energy measurements")
            diagnostics["energy"] = {
                "status": "COLLECTED" if "package_j_per_100_tokens" in metrics else "UNAVAILABLE",
                "evidence_run_ids": [run.run_id for run in energy_runs],
                "reason": missing.get("package_j_per_100_tokens"),
            }
        return TrialSummary(
            **base, status="COMPLETED", run_ids=run_ids, partition=next(iter(partitions)),
            metrics=metrics, metric_signatures=signatures, missing=missing,
            quality=quality, diagnostics=diagnostics if self.spec.workloads else {},
        )

    def _quality(self, manifest, scores):
        snapshot = self.workloads[manifest.spec.workload]
        dataset, samples = snapshot[0], workload_samples(snapshot)
        categories = {sample.sample_id: sample.scorer for sample in samples}
        grouped = defaultdict(list)
        for score in scores:
            grouped[categories[score.sample_id]].append(score.passed if score.passed is not None else score.value == 1)
        outcomes = [passed for values in grouped.values() for passed in values]
        if not outcomes:
            raise ValueError("No eligible quality outcomes")
        return {
            "split": dataset.split, "split_hash": dataset.fingerprint, "eligible_count": len(outcomes),
            "passed_count": sum(outcomes),
            "scorer_hash": fingerprint(sorted({(score.metric, score.method) for score in scores})),
            "unavailable": dataset.unavailable, "evidence_run_id": manifest.run_id,
            "overall_pass_rate": mean(outcomes),
            "pass_rates_by_task": {name: mean(values) for name, values in grouped.items()},
        }

    def refresh(self):
        by_candidate = defaultdict(list)
        observed, errors = {}, {}
        for manifest in self.store.index.manifests():
            by_candidate[manifest.spec.candidate_id].append(manifest)
            if manifest.status == "COMPLETED":
                try:
                    observed[manifest.run_id] = self.observations(manifest)
                except (OSError, ValueError, RuntimeError, KeyError) as error:
                    errors[manifest.run_id] = str(error)
        trials = tuple(
            self._summarize(candidate, by_candidate[candidate.candidate_id], observed)
            for candidate in self.store.candidates()
        )
        feedback = FeedbackSummary(
            experiment_id=self.spec.experiment_id, trials=trials,
            pareto_candidate_ids=frontier(trials, self.spec.goal.objectives),
        )
        recommendation = self._recommend(trials, by_candidate, observed)
        self._publish(feedback, recommendation, observed, errors)
        return feedback, recommendation, set(observed)

    def _recommend(self, trials, by_candidate, observed):
        confirmations = {name: profile for name, profile in self.spec.profiles.items() if profile.schedule == "confirmation"}
        if not confirmations:
            return recommend(trials, self.spec.goal, simulated=self.spec.simulated)
        remaining = list(trials)
        while remaining:
            best = recommend(tuple(remaining), self.spec.goal, simulated=self.spec.simulated)
            if best.status == "NO_FEASIBLE_MEASURED_CANDIDATE":
                return best
            candidate_id = best.selected_candidate_id
            expected = {(name, repeat) for name, profile in confirmations.items() for repeat in range(profile.repeats)}
            attempts = {
                (run.spec.profile, run.spec.repeat): run for run in by_candidate[candidate_id]
                if run.spec.profile in confirmations and run.status != "INTERRUPTED"
            }
            if not expected <= attempts.keys():
                return best.model_copy(update={"status": "PROVISIONAL"})
            checked = [attempts[slot] for slot in sorted(expected)]
            metrics = defaultdict(list)
            if all(run.run_id in observed for run in checked):
                for run in checked:
                    observations, scores = observed[run.run_id][1:]
                    if confirmations[run.spec.profile].score_quality:
                        quality = self._quality(run, scores)
                        metrics["overall_pass_rate"].append(quality["overall_pass_rate"])
                        for name, rate in quality["pass_rates_by_task"].items():
                            metrics[f"pass_rate_{name}"].append(rate)
                    else:
                        for observation in observations:
                            if observation.value is not None:
                                metrics[observation.metric].append(observation.value)
                if all(item.metric in metrics and item.accepts(median(metrics[item.metric])) for item in self.spec.goal.constraints):
                    return best.model_copy(update={
                        "status": "VALIDATED",
                        "confirmation_run_ids": tuple(run.run_id for run in checked),
                        "confirmation_metrics": {key: median(values) for key, values in metrics.items()},
                    })
            remaining = [trial for trial in remaining if trial.candidate_id != candidate_id]
        return recommend((), self.spec.goal, simulated=self.spec.simulated)

    def _publish_feedback_map(self, feedback, recommendation):
        path = self.store.analysis_dir
        cells = defaultdict(list)
        for trial in feedback.trials:
            cells[(trial.parameters["backend"], trial.parameters["quantization"])].append(trial)
        matrix = []
        for backend in self.spec.matrix["backend"]:
            for quantization in self.spec.matrix["quantization"]:
                trials = tuple(cells[(backend, quantization)])
                selected = recommend(trials, self.spec.goal, simulated=self.spec.simulated)
                elite = next((trial for trial in trials if trial.candidate_id == selected.selected_candidate_id), None)
                best_measured = elite or max(
                    (trial for trial in trials if trial.status == "COMPLETED"),
                    key=lambda trial: trial.metrics.get("decode_tps", 0), default=None,
                )
                matrix.append({
                    "backend": backend, "quantization": quantization,
                    "support_status": best_measured.status if best_measured else (trials[0].status if trials else "PENDING"),
                    "support_reason": trials[0].missing.get("candidate") if trials else None,
                    "best_candidate_id": elite.candidate_id if elite else None,
                    "benchmarked_candidate_id": best_measured.candidate_id if best_measured else None,
                    "benchmark_median_tps": best_measured.metrics.get("decode_tps") if best_measured else None,
                    "ttft_p50_ms": best_measured.metrics.get("ttft_ms") if best_measured else None,
                    "overall_pass_rate": best_measured.quality.get("overall_pass_rate") if best_measured else None,
                    "pass_rates_by_task": best_measured.quality.get("pass_rates_by_task", {}) if best_measured else {},
                    "trace_evidence_refs": best_measured.diagnostics if best_measured else {"status": "NOT_COLLECTED"},
                    "cell_diagnostics": [
                        {"candidate_id": trial.candidate_id, **trial.diagnostics} for trial in trials
                        if trial.diagnostics.get("status") == "COLLECTED"
                    ],
                    "pareto_candidate_ids": frontier(trials, self.spec.goal.objectives),
                    "tested_candidates": [trial.model_dump(mode="json") for trial in trials],
                })
        write_atomic(path / "configuration_map.json", json.dumps(matrix, indent=2) + "\n")
        quantizations = self.spec.matrix["quantization"]
        backends = self.spec.matrix["backend"]
        table = ["# Feedback Configuration Map", "",
                 "Each cell shows median decode TPS, first-chunk TTFT, development pass rate and diagnostic run count.", "",
                 "| Backend | " + " | ".join(map(str, quantizations)) + " |",
                 "| --- | " + " | ".join("---" for _ in quantizations) + " |"]
        for backend in backends:
            values = []
            for cell in matrix:
                if cell["backend"] != backend:
                    continue
                if cell["benchmark_median_tps"] is None:
                    values.append(cell["support_status"])
                    continue
                trace_count = sum(profile["repeats"] for profile in cell["cell_diagnostics"])
                latency = f"{cell['ttft_p50_ms']:.1f} ms" if cell["ttft_p50_ms"] is not None else "TTFT unavailable"
                quality = f"{cell['overall_pass_rate']:.1%} pass" if cell["overall_pass_rate"] is not None else "quality unavailable"
                values.append(f"{cell['benchmark_median_tps']:.1f} tok/s · {latency} · {quality} · {trace_count} traces")
            table.append(f"| {backend} | " + " | ".join(values) + " |")
        write_atomic(path / "configuration_map.md", "\n".join(table) + "\n")
        guide = ["# Optimization Guide", "", f"Recommendation status {recommendation.status}.", ""]
        if recommendation.selected_candidate_id:
            guide += [f"Selected configuration {recommendation.selected_candidate_id}.", ""]
        for run_id in recommendation.evidence_run_ids + recommendation.confirmation_run_ids:
            guide.append(f"- [Run {run_id}](../runs/{run_id}/manifest.json)")
        for entry in sorted((self.store.directory / "advisor_rounds").glob("*.json")):
            round_record = json.loads(entry.read_text(encoding="utf-8"))
            guide += ["", f"## Round {int(entry.stem)}", ""]
            for proposal in round_record["proposals"]:
                candidate_id = f"c-{fingerprint(proposal['parameters'])}"
                trial = next((item for item in feedback.trials if item.candidate_id == candidate_id), None)
                if trial is None:
                    continue
                rationale = " ".join((proposal.get("rationale") or "").split())
                guide.append(f"- {candidate_id} ({trial.status}). Proposed rationale: {rationale}")
                for run_id in trial.run_ids:
                    guide.append(f"  - [Measured run {run_id}](../runs/{run_id}/manifest.json)")
        write_atomic(path / "optimization_guide.md", "\n".join(guide) + "\n")

    def _publish(self, feedback, recommendation, observed, errors):
        path = self.store.analysis_dir
        write_atomic(path / "feedback.json", feedback.model_dump_json(indent=2) + "\n")
        write_atomic(path / "recommendations.json", recommendation.model_dump_json(indent=2) + "\n")
        observations = [item for _, items, _ in observed.values() for item in items]
        write_atomic(path / "observations.jsonl", "".join(item.model_dump_json() + "\n" for item in observations))
        write_atomic(path / "evaluation.jsonl", "".join(
            json.dumps({"run_id": run_id, **score.model_dump(mode="json")}) + "\n"
            for run_id, (_, _, scores) in observed.items() for score in scores
        ))
        _write_parquet(path / "metrics.parquet", [item.model_dump(mode="json") for item in observations], OBSERVATION_COLUMNS)
        rows = [{
            "candidate_id": trial.candidate_id, "status": trial.status, "partition": trial.partition,
            "simulated": trial.simulated, "run_ids": list(trial.run_ids),
            "parameters_json": json.dumps(trial.parameters, sort_keys=True),
            "metrics": list(trial.metrics.items()), "missing": list(trial.missing.items()),
        } for trial in feedback.trials]
        _write_parquet(path / "trials.parquet", rows, TRIAL_COLUMNS)
        pareto = set(feedback.pareto_candidate_ids)
        _write_parquet(path / "pareto.parquet", [row for row in rows if row["candidate_id"] in pareto], TRIAL_COLUMNS)
        write_atomic(path / "validation_errors.json", json.dumps(errors, indent=2) + "\n")
        parameters = sorted({name for trial in feedback.trials for name in trial.parameters})
        metrics = sorted({name for trial in feedback.trials for name in trial.metrics})
        csv_file = io.StringIO(newline="")
        writer = csv.writer(csv_file)
        writer.writerow(["candidate_id", "status", "simulated", *parameters, *metrics, "run_ids", "missing"])
        for trial in feedback.trials:
            writer.writerow([
                trial.candidate_id, trial.status, trial.simulated,
                *(trial.parameters.get(name) for name in parameters),
                *(trial.metrics.get(name) for name in metrics),
                json.dumps(trial.run_ids), json.dumps(trial.missing, sort_keys=True),
            ])
        write_atomic(path / "tradeoffs.csv", csv_file.getvalue())
        write_atomic(self.store.directory / RUN_LOG_FILENAME, render_run_log(
            self.store.directory, self.spec, feedback, recommendation,
        ))
        if self.spec.followup_matrix and {"backend", "quantization"} <= self.spec.matrix.keys():
            self._publish_feedback_map(feedback, recommendation)
