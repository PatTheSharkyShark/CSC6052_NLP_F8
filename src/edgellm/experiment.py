from functools import lru_cache
from collections import Counter
from pathlib import Path
from subprocess import SubprocessError

from edgellm.analysis.compare import ConfigurationArchive
from edgellm.core.capability import CapabilityResolver, hardware_info
from edgellm.core.planner import Planner
from edgellm.core.schema import ExperimentSpec
from edgellm.core.scheduler import ExperimentScheduler
from edgellm.explorer.map_elites import MapElitesAdvisor
from edgellm.plugins import default_registry
from edgellm.storage.artifacts import ResultStore


class Experiment:
    def __init__(self, spec: ExperimentSpec, base: Path, registry=None):
        self.spec = spec
        self.base = base
        self.registry = registry if registry is not None else default_registry()
        self.runtimes = {name: self._create("runtime", item) for name, item in spec.runtimes.items()}
        self.dataset = self._create("dataset", spec.dataset)
        self.planner = Planner(spec, CapabilityResolver(self.runtimes, self.dataset))

    def _create(self, kind, item):
        return self.registry.create(kind, item, self.base)

    def _planned_space(self):
        space = self.planner.space()
        search = self._create("search", self.spec.search)
        if isinstance(search, MapElitesAdvisor):
            return space, search.seeds(space, self.spec.search_axes)
        return space, None

    def plan(self):
        space, seeds = self._planned_space()
        if seeds is None:
            return [candidate.model_dump(mode="json") for candidate in space]
        return {
            "theoretical_configurations": len(space),
            "legal_configurations": sum(candidate.supported for candidate in space),
            "filtered_reasons": dict(Counter(candidate.reason for candidate in space if not candidate.supported)),
            "round0": [candidate.model_dump(mode="json") for candidate in seeds],
        }

    def probe(self):
        try:
            dataset, _ = self.dataset.snapshot()
            data = {"ready": True, **dataset.model_dump(mode="json")}
        except (OSError, ValueError, RuntimeError) as error:
            data = {"ready": False, "reason": str(error)}
        checks = []
        space, seeds = self._planned_space()
        for candidate in space if seeds is None else seeds:
            parameters = candidate.proposal.parameters
            item = {"candidate_id": candidate.candidate_id, "parameters": parameters}
            if not candidate.supported:
                checks.append({**item, "ready": False, "reason": candidate.reason})
                continue
            try:
                info = self.runtimes[parameters["runtime"]].preflight(parameters)
                checks.append({**item, "ready": True, **info})
            except (OSError, ValueError, RuntimeError, SubprocessError) as error:
                checks.append({**item, "ready": False, "reason": str(error)})
        collectors = {}
        scheduled = {name for profile in self.spec.profiles.values() for name in profile.collectors}
        for name, registration in self.spec.collectors.items():
            collector = self._create("collector", registration)
            applies = getattr(collector, "applies", None)
            if name not in scheduled or (applies is not None and all(
                    not applies(item["parameters"]) for item in checks)):
                collectors[name] = {"ready": False, "optional": True,
                                    "reason": "Collector is outside the configured measurement profiles or backend"}
                continue
            try:
                collectors[name] = {"ready": True, **collector.probe()}
            except (OSError, ValueError, RuntimeError, SubprocessError) as error:
                collectors[name] = {"ready": False, "reason": str(error),
                                    **({"optional": True} if getattr(collector, "optional", False) else {})}
        return {
            "ready": data["ready"] and bool(checks)
            and all(item["ready"] or item.get("optional", False) for item in (*checks, *collectors.values())),
            "hardware": hardware_info(), "dataset": data, "candidates": checks, "collectors": collectors,
        }

    def components(self):
        dataset, samples = self.dataset.snapshot()
        workloads = {"default": (dataset, samples)}
        held_out = {
            profile.workload for profile in self.spec.profiles.values()
            if profile.schedule == "confirmation" and profile.score_quality
        }
        for name, item in self.spec.workloads.items():
            provider = self._create("dataset", item)
            manifest = getattr(provider, "manifest", None)
            if name in held_out and manifest is not None:
                metadata = manifest()

                @lru_cache(maxsize=1)
                def load(provider=provider, metadata=metadata):
                    actual, samples = provider.snapshot()
                    if actual != metadata:
                        raise ValueError("Held-out workload manifest changed after planning")
                    return samples

                workloads[name] = (metadata, load)
            else:
                workloads[name] = provider.snapshot()
        store = ResultStore((self.base / self.spec.results_dir).resolve(), self.spec.experiment_id)
        archive = ConfigurationArchive(
            self.spec, store, dataset, samples,
            tuple(self._create("evaluator", item) for item in self.spec.evaluators),
            tuple(self._create("analyzer", item) for item in self.spec.analyzers),
            workloads=workloads,
        )
        return dataset, samples, store, archive

    def run(self, *, retry_failed: bool = False):
        dataset, samples, store, archive = self.components()
        collectors = {name: self._create("collector", item) for name, item in self.spec.collectors.items()}
        profile, = (item for item in self.spec.profiles.values() if item.contributes_to_comparison)
        if intrusive := [name for name in profile.collectors if not collectors[name].benchmark_safe]:
            raise ValueError(f"Comparison profile uses intrusive collectors: {', '.join(intrusive)}")
        scheduler = ExperimentScheduler(
            self.spec, self.planner, self._create("search", self.spec.search), store, archive,
            dataset, samples, self.runtimes, collectors, self.base, workloads=archive.workloads,
        )
        feedback, recommendation = scheduler.run(retry_failed=retry_failed)
        return store.directory, feedback, recommendation
