import json
import time
from itertools import count
from uuid import uuid4

from edgellm.analysis.recommend import recommend
from edgellm.core.capability import measure_host_policy, thermal_start_c
from edgellm.core.planner import fingerprint
from edgellm.core.runner import execute_run
from edgellm.core.schema import CandidateProposal
from edgellm.datasets.base import workload_samples
from edgellm.explorer.map_elites import MapElitesAdvisor, with_parent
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
            full_space = self.planner.space()
            map_search = isinstance(self.search, MapElitesAdvisor)
            map_pool = {candidate.candidate_id: candidate for candidate in full_space if candidate.supported} if map_search else None
            space = self._map_seeds(full_space, map_pool) if map_search else full_space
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
            if self.spec.followup_matrix or map_search:
                feedback, recommendation, verified = self._diagnostics(feedback, recommendation, verified, legal, retry_failed)
                feedback, recommendation, verified = self._feedback_rounds(
                    feedback, recommendation, verified, set(legal), retry_failed, map_pool=map_pool,
                )
            while recommendation.status == "PROVISIONAL":
                finalists = {candidate.candidate_id: candidate for candidate in self.store.candidates()}
                candidate = finalists[recommendation.selected_candidate_id]
                if not self._execute(candidate, verified, retry_failed, schedule="confirmation"):
                    break
                feedback, recommendation, verified = self.archive.refresh()
            return feedback, recommendation

    def _map_seeds(self, full_space, pool):
        path = self.store.directory / "round0_selection.json"
        if path.is_file():
            selected = json.loads(path.read_text(encoding="utf-8"))
            if any(candidate_id not in pool for candidate_id in selected):
                raise ValueError("A pinned Round 0 configuration is no longer available")
            seeds = tuple(pool[candidate_id] for candidate_id in selected)
            minimum = self.search.settings.round0_min_runtimes
            if minimum > 1 and len({c.proposal.parameters["runtime"] for c in seeds}) < minimum:
                raise ValueError("Pinned Round 0 does not meet the runtime minimum")
            return seeds
        if self.search.settings.corner_center_seeds:
            selection = self.search.seed_strata(full_space, self.spec.search_axes)
            seeds = tuple(candidate for candidate, _ in selection)
            write_atomic(self.store.directory / "round0_sampling.json",
                         json.dumps([record for _, record in selection], indent=2) + "\n")
        else:
            seeds = self.search.seeds(full_space, self.spec.search_axes)
        write_atomic(path, json.dumps([candidate.candidate_id for candidate in seeds], indent=2) + "\n")
        return seeds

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
            if getattr(self.search.settings, "resource_feedback", False):
                partial_ids = {
                    trial.candidate_id for trial in candidates
                    if trial.parameters.get("backend") == "rocm"
                    and type(trial.parameters.get("gpu_layers")) is int
                }
                if partial_ids.isdisjoint(chosen):
                    anomaly = next((trial for trial in remaining if trial.candidate_id in partial_ids), anomaly)
            if anomaly is not None:
                chosen.append(anomaly.candidate_id)
            write_atomic(path, json.dumps(chosen, indent=2) + "\n")
        for candidate_id in chosen:
            self._execute(legal[candidate_id], verified, retry_failed, schedule="diagnostic")
        return self.archive.refresh()

    def _feedback_rounds(self, feedback, recommendation, verified, baseline, retry_failed, *, map_pool=None):
        if not callable(getattr(self.search, "propose_round", None)):
            raise ValueError("The configured search policy does not support feedback rounds")
        folder = self.store.directory / "advisor_rounds"
        folder.mkdir(exist_ok=True)
        candidate_rounds = dict.fromkeys(sorted(baseline), 0)
        seen = set(baseline)
        settings = self.search.settings
        legacy_limit = settings.max_rounds is not None or settings.max_candidates is not None
        stop_on_stable = settings.stop_on_stable_with_budget or not legacy_limit
        winner, streak = None, 0
        rounds = []
        previous_round_ids = ()
        axes = self.spec.search_axes if map_pool is not None else self.spec.followup_matrix
        for number in count(1):
            path = folder / f"{number:02}.json"
            if stop_on_stable and streak >= settings.stable_winner_rounds and not path.exists():
                stop_reason = "stable_winner"
                break
            direct = getattr(self.search, "direct_only", False)
            limit = self.search.batch_size if direct else settings.round_size
            if settings.max_candidates is not None:
                limit = min(limit, settings.max_candidates - len(seen - baseline))
            if limit <= 0 or (settings.max_rounds is not None and number > settings.max_rounds):
                stop_reason = "budget_limit" if settings.stop_on_stable_with_budget else "legacy_budget"
                break
            if path.is_file():
                record = json.loads(path.read_text(encoding="utf-8"))
                proposals = tuple(CandidateProposal.model_validate(item) for item in record["proposals"])
            else:
                if map_pool is None:
                    options = self.planner.followups(feedback.trials, seen)
                else:
                    remaining = tuple(candidate for cid, candidate in map_pool.items() if cid not in seen)
                    measured = feedback.model_copy(update={
                        "trials": tuple(trial for trial in feedback.trials if trial.candidate_id in seen),
                    })
                    elites = self.search.elites(measured, self.spec.goal, simulated=self.spec.simulated)
                    options = self.search.anchor_options(remaining, elites, axes)
                if not options:
                    stop_reason = "no_legal_candidates"
                    break
                record, proposals = self.search.propose_round(
                    self.spec.goal, feedback, options, axes, number, limit,
                    folder / f"{number:02}-{uuid4().hex}.log",
                    previous_round_ids=previous_round_ids,
                    candidate_rounds=candidate_rounds,
                )
                if map_pool is not None:
                    record["advisor_anchors"] = [item.model_dump(mode="json") for item in proposals]
                    legal_anchors = {candidate.candidate_id: candidate for candidate in options}
                    anchors = tuple(self.search.admit_anchor(self.planner, proposal, legal_anchors)
                                    for proposal in proposals)
                    if direct:
                        record["proposal_mode"] = "direct_only"
                    else:
                        proposals = tuple(candidate.proposal for candidate in self.search.expand(
                            anchors, remaining, elites, axes))
                record["proposals"] = [item.model_dump(mode="json") for item in proposals]
                write_atomic(path, json.dumps(record, indent=2) + "\n")
            if direct and (record.get("source") != "llm_guided_search"
                           or record["proposals"] != record.get("advisor_anchors")):
                raise ValueError("Direct LLM batch contains non-Advisor proposals")
            if not proposals:
                stop_reason = "duplicate_retry_exhausted" if record.get("retry_exhausted") else "no_proposals"
                break
            batch_limit = limit if direct or map_pool is None else self.search.batch_size
            if len(proposals) > batch_limit or not record["advisor_stopped"]:
                raise ValueError("Feedback record exceeded its budget or failed advisor isolation")
            anchor_ids = {
                f"c-{fingerprint(item['parameters'])}" for item in record.get("advisor_anchors", ())
            }
            if len(anchor_ids) > limit:
                raise ValueError("Feedback record contains too many Advisor anchors")
            measured_this_round = {}
            for proposal in proposals:
                if map_pool is None:
                    parent = tuple(trial for trial in feedback.trials if trial.candidate_id == proposal.parent_candidate_id)
                    legal = {item.candidate_id: item for item in self.planner.followups(parent, seen)}
                else:
                    cid = f"c-{fingerprint(proposal.parameters)}"
                    if cid in seen or cid not in map_pool or proposal.parent_candidate_id not in seen | anchor_ids:
                        raise ValueError("Invalid or duplicate MAP-Elites candidate")
                    legal = {cid: with_parent(map_pool[cid], proposal.parent_candidate_id)}
                candidate = self.planner.accept(proposal, legal)
                self.store.register(candidate)
                self.store.record_proposal(candidate)
                self._execute(candidate, verified, retry_failed)
                seen.add(candidate.candidate_id)
                candidate_rounds[candidate.candidate_id] = number
                measured_this_round[candidate.candidate_id] = candidate
            feedback, recommendation, verified = self.archive.refresh()
            if settings.trace_followups:
                traced = False
                for trial in feedback.trials:
                    candidate = measured_this_round.get(trial.candidate_id)
                    if candidate and trial.status == "COMPLETED" and "profiles" not in trial.missing:
                        traced |= self._execute(candidate, verified, retry_failed, schedule="diagnostic")
                if traced:
                    feedback, recommendation, verified = self.archive.refresh()
                previous_round_ids = tuple(measured_this_round)
            # On resume, refresh can include later rounds. Rank only candidates reached so far.
            trials = tuple(trial for trial in feedback.trials if trial.candidate_id in seen)
            best = recommend(trials, self.spec.goal, simulated=self.spec.simulated).selected_candidate_id
            has_new_evidence = any(
                trial.candidate_id in measured_this_round and trial.status == "COMPLETED" for trial in trials
            )
            if best is None or not has_new_evidence:
                streak = 0
            else:
                streak = streak + 1 if best == winner else 1
            winner = best
            rounds.append({"round": number, "winner_candidate_id": winner, "stable_winner_rounds": streak})
        summary = {"stop_reason": stop_reason, "required_stable_winner_rounds": settings.stable_winner_rounds,
                   "rounds": rounds}
        write_atomic(self.store.analysis_dir / "feedback_stop.json", json.dumps(summary, indent=2) + "\n")
        if map_pool is not None:
            elites = self.search.elites(feedback, self.spec.goal, simulated=self.spec.simulated)
            entries = [trial.model_dump(mode="json") for trial in elites.values()]
            write_atomic(self.store.analysis_dir / "map_elites.json", json.dumps(entries, indent=2) + "\n")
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
                retain=self.archive.retain if self.spec.dump is not None else None,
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
