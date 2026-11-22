import json
import time
from uuid import uuid4

from edgellm.core.planner import fingerprint
from edgellm.core.capability import measure_host_policy, thermal_start_c
from edgellm.core.runner import execute_run
from edgellm.core.schema import CandidateProposal
from edgellm.datasets.base import workload_samples
from edgellm.storage.artifacts import write_atomic


class ExperimentScheduler:
    def __init__(self, spec, planner, search, store, archive, dataset, samples, runtimes, collectors, base, *, workloads=None):
        self.spec = spec
        self.planner = planner
        self.search = search
        self.store = store
        self.archive = archive
        self.dataset = dataset
        self.samples = samples
        self.runtimes = runtimes
        self.collectors = collectors
        self.base = base
        self.workloads = workloads or {"default": (dataset, samples)}

    def run(self, *, retry_failed: bool = False):
        with self.store.exclusive():
            provenance = {
                "dataset": self.dataset.model_dump(mode="json"), "config_base": str(self.base),
            }
            self._host_policy = measure_host_policy() if self.spec.device_id is not None else None
            if self._host_policy is not None:
                provenance["host_policy"] = self._host_policy
            if self.spec.workloads:
                provenance["workloads"] = {
                    name: dataset.model_dump(mode="json") for name, (dataset, _) in self.workloads.items()
                }
            self.store.pin(self.spec, provenance)
            space = self.planner.space()
            legal = {candidate.candidate_id: candidate for candidate in space}
            for candidate in space:
                self.store.register(candidate)
            feedback, recommendation, verified = self.archive.refresh()
            seen = {manifest.spec.candidate_id for manifest in self.store.index.manifests()} & legal.keys()
            for candidate in space:
                if candidate.candidate_id in seen and candidate.supported:
                    if self._execute(candidate, verified, retry_failed):
                        feedback, recommendation, verified = self.archive.refresh()
            while True:
                if self.spec.candidate_budget is not None and len(seen) >= self.spec.candidate_budget:
                    break
                available = tuple(
                    candidate for candidate in space
                    if candidate.supported and candidate.candidate_id not in seen
                )
                proposal = self.search.propose(self.spec.goal, available, feedback.trials)
                if proposal is None:
                    break
                candidate = self.planner.accept(proposal, legal)
                candidate_id = candidate.candidate_id
                if candidate_id in seen:
                    raise ValueError("Search policy repeated an already attempted candidate")
                self.store.record_proposal(candidate)
                self._execute(candidate, verified, retry_failed=False)
                seen.add(candidate_id)
                feedback, recommendation, verified = self.archive.refresh()
            if self.spec.followup_matrix:
                feedback, recommendation, verified = self._diagnostics(feedback, recommendation, verified, legal, retry_failed)
                feedback, recommendation, verified = self._feedback_rounds(feedback, recommendation, verified, set(legal), retry_failed)
            while recommendation.status == "PROVISIONAL":
                finalists = {candidate.candidate_id: candidate for candidate in self.store.candidates()}
                candidate = finalists[recommendation.selected_candidate_id]
                if not self._execute(candidate, verified, retry_failed, schedule="confirmation"):
                    break
                feedback, recommendation, verified = self.archive.refresh()
            return feedback, recommendation

    def _diagnostics(self, feedback, recommendation, verified, legal, retry_failed):
        if not any(profile.schedule == "diagnostic" for profile in self.spec.profiles.values()):
            return feedback, recommendation, verified
        path = self.store.directory / "diagnostic_selection.json"
        if path.is_file():
            chosen = json.loads(path.read_text(encoding="utf-8"))
        else:
            completed = [trial for trial in feedback.trials if trial.status == "COMPLETED" and trial.candidate_id in legal]
            candidates = sorted(completed, key=lambda trial: (-trial.metrics.get("decode_tps", 0), trial.candidate_id))
            baseline = next((trial for trial in candidates if trial.parameters.get("backend") == "cpu"
                             and trial.parameters.get("quantization") == "Q8_0"), candidates[0] if candidates else None)
            best = next((trial for trial in candidates if trial.candidate_id == recommendation.selected_candidate_id), None)
            chosen = list(dict.fromkeys(item.candidate_id for item in (baseline, best) if item is not None))
            remaining = [trial for trial in candidates if trial.candidate_id not in chosen]
            anomaly = next((trial for trial in remaining if trial.parameters.get("backend") == "rocm"), None)
            anomaly = anomaly or next((trial for trial in remaining if trial.candidate_id in feedback.pareto_candidate_ids), None)
            if anomaly is not None:
                chosen.append(anomaly.candidate_id)
            write_atomic(path, json.dumps(chosen, indent=2) + "\n")
        for candidate_id in chosen:
            self._execute(legal[candidate_id], verified, retry_failed, schedule="diagnostic")
        return self.archive.refresh()

    def _feedback_rounds(self, feedback, recommendation, verified, baseline, retry_failed):
        if not callable(getattr(self.search, "propose_round", None)):
            raise ValueError("The configured search policy does not support feedback rounds")
        folder = self.store.directory / "advisor_rounds"
        folder.mkdir(exist_ok=True)
        seen = set(baseline)
        remaining = self.search.settings.max_candidates
        for number in range(1, self.search.settings.max_rounds + 1):
            if remaining <= 0:
                break
            path = folder / f"{number:02}.json"
            if path.is_file():
                record = json.loads(path.read_text(encoding="utf-8"))
                proposals = tuple(CandidateProposal.model_validate(item) for item in record["proposals"])
            else:
                options = self.planner.followups(feedback.trials, seen)
                if not options:
                    break
                record, proposals = self.search.propose_round(
                    self.spec.goal, feedback, options, self.spec.followup_matrix, number, remaining,
                    folder / f"{number:02}-{uuid4().hex}.log",
                )
                record["proposals"] = [item.model_dump(mode="json") for item in proposals]
                write_atomic(path, json.dumps(record, indent=2) + "\n")
            if not proposals:
                break
            if len(proposals) > min(remaining, self.search.settings.round_size) or not record["advisor_stopped"]:
                raise ValueError("Feedback record exceeded its budget or failed advisor isolation")
            for proposal in proposals:
                parent = tuple(trial for trial in feedback.trials if trial.candidate_id == proposal.parent_candidate_id)
                legal = {item.candidate_id: item for item in self.planner.followups(parent, seen)}
                candidate = self.planner.accept(proposal, legal)
                self.store.register(candidate)
                self.store.record_proposal(candidate)
                self._execute(candidate, verified, retry_failed)
                seen.add(f"c-{fingerprint(proposal.parameters)}")
                remaining -= 1
            feedback, recommendation, verified = self.archive.refresh()
        return feedback, recommendation, verified

    def _execute(self, candidate, verified, retry_failed, schedule="all"):
        prior = self.store.index.manifests(candidate.candidate_id)
        executed = False
        for run in self.planner.runs(candidate, schedule):
            attempts = [previous for previous in prior if previous.spec == run]
            if any(previous.run_id in verified for previous in attempts):
                continue
            if attempts and attempts[-1].status != "INTERRUPTED" and not retry_failed:
                continue
            snapshot = self.workloads[run.workload]
            advisor = getattr(self.search, "advisor", None)
            conditions = self._start_conditions()
            execute_run(
                run, self.store, snapshot[0], workload_samples(snapshot), self.runtimes[run.parameters["runtime"]],
                self.collectors, simulated=self.spec.simulated, advisor_active=advisor.active if advisor is not None else None,
                start_conditions=conditions,
            )
            executed = True
        return executed

    def _start_conditions(self):
        if self._host_policy is None:
            return None
        if measure_host_policy() != self._host_policy:
            raise ValueError("Host driver or power policy changed during the experiment")
        limits = self.spec.thermal_start_max_c
        started = time.monotonic()
        while True:
            readings = thermal_start_c()
            missing = limits.keys() - readings.keys()
            if missing:
                raise ValueError(f"Missing thermal sensors: {', '.join(sorted(missing))}")
            if all(readings[name] <= maximum for name, maximum in limits.items()):
                return {"device_id": self.spec.device_id, "temperatures_c": readings,
                        "limits_c": limits, "cooldown_s": time.monotonic() - started}
            if time.monotonic() - started >= 120:
                raise TimeoutError(f"Host did not cool to the configured starting temperatures: {readings}")
            time.sleep(2)
