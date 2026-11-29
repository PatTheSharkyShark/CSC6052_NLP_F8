import hashlib
import json
import re
import threading
import time
from pathlib import Path
from statistics import fmean

import yaml

from edgellm.core.capability import hardware_info, measure_host_policy, thermal_start_c
from edgellm.core.runner import execute_run
from edgellm.core.schema import ExperimentSpec, RunManifest, TelemetrySample
from edgellm.dashboard.evidence import read_json, read_lines
from edgellm.feedback_comparison import POLICIES, _hardware_lock
from edgellm.plugins import default_registry
from edgellm.storage.artifacts import ResultStore, write_atomic

DURATION_S = 600
WINDOW_S = 60


def _confirmed_inputs(archive, branch):
    if branch not in POLICIES:
        raise ValueError("Choose one of the archived feedback policies")
    base = archive / branch / archive.name
    lock_path = base / "experiment.yaml"
    lock = yaml.safe_load(lock_path.read_text(encoding="utf-8"))
    spec = ExperimentSpec.model_validate(lock["experiment"])
    final = read_json(base / "analysis/recommendations.json", {})
    if final.get("status") != "VALIDATED" or spec.simulated:
        raise ValueError("Sustained assessment requires a validated, measured recommendation")
    for rid in final.get("confirmation_run_ids", []):
        if re.fullmatch(r"r-[a-zA-Z0-9]+", rid) is None:
            continue
        manifest_path = base / "runs" / rid / "manifest.json"
        if not manifest_path.is_file():
            continue
        raw = RunManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        if (not raw.simulated and raw.status == "COMPLETED" and raw.dataset
                and raw.spec.profile == "confirmation_benchmark"
                and raw.spec.candidate_id == final.get("selected_candidate_id")):
            return lock, spec, raw, manifest_path
    raise ValueError("No completed speed confirmation matches the archived recommendation")


class SustainedSensors:
    """Sample the same temperatures used by the scheduler plus readable clocks."""

    def __init__(self, pci):
        self.device = Path("/sys/bus/pci/devices") / pci if pci else None

    def prepare(self, run, directory):
        self.done = threading.Event()
        self.samples = []

    def start(self):
        self.worker = threading.Thread(target=self._collect, name="sustained-sensors", daemon=True)
        self.worker.start()

    def _collect(self):
        while not self.done.is_set():
            stamp = time.monotonic_ns()
            for name, value in self._read_sensors():
                self.samples.append(TelemetrySample(
                    name=name, timestamp_ns=stamp, clock="monotonic", source="sysfs",
                    value=value, unit="°C" if name.endswith("_temp") else "MHz", domain=name,
                ))
            self.done.wait(1.0)

    def _read_sensors(self):
        try:
            yield from ((name + "_temp", value) for name, value in thermal_start_c().items())
        except (ValueError, OSError):
            pass
        frequencies = []
        for path in Path("/sys/devices/system/cpu/cpufreq").glob("policy*/scaling_cur_freq"):
            try:
                frequencies.append(int(path.read_text()) / 1000)
            except (ValueError, OSError):
                continue
        if frequencies:
            yield "cpu_policy_mean_clock", fmean(frequencies)
        if self.device:
            try:
                table = (self.device / "pp_dpm_sclk").read_text()
                current = re.search(r"(\d+)\s*Mhz\s*\*", table, re.IGNORECASE)
                if current:
                    yield "gpu_selected_dpm_clock", int(current.group(1))
            except OSError:
                pass

    def observe(self, output):
        pass

    def stop(self):
        self.done.set()
        self.worker.join()
        return tuple(self.samples)


def summarize_run(run_dir, manifest):
    events = list(read_lines(run_dir / "events.jsonl"))
    timing = next((event["payload"] for event in events if event["event"] == "SUSTAINED_START"), None)
    finished = next((event["timestamp_ns"] for event in events if event["event"] == "SUSTAINED_END"), None)
    if timing is None or finished is None or finished < timing["deadline_ns"] or manifest.status != "COMPLETED":
        raise ValueError("The run has no completed sustained interval")
    ends = {event["sample_id"]: event["timestamp_ns"] for event in events if event["event"] == "REQUEST_END"}
    outputs = list(read_lines(run_dir / "outputs.jsonl"))
    readings = list(read_lines(run_dir / "telemetry.jsonl"))
    windows = []
    step = WINDOW_S * 1_000_000_000
    start = timing["start_ns"]
    for lower in range(start, timing["deadline_ns"], step):
        upper = min(lower + step, timing["deadline_ns"])
        batch = [row["native"] for row in outputs if lower <= ends.get(row["sample_id"], -1) < upper]
        counts = [(row.get("usage") or {}).get("completion_tokens") for row in batch]
        known = [value for value in counts if type(value) is int and value >= 0]
        tokens = sum(known) if len(known) == len(batch) else None
        intervals = [(row.get("timings") or {}, count) for row, count in zip(batch, counts)]
        complete = [(row["predicted_ms"], count) for row, count in intervals
                    if type(count) is int and count > 0 and row.get("predicted_n") == count
                    and isinstance(row.get("predicted_ms"), (int, float))]
        series = {}
        for row in readings:
            if row["clock"] == "monotonic" and lower <= row["timestamp_ns"] < upper:
                key = (row["name"], row["domain"], row["unit"])
                series.setdefault(key, []).append(row["value"])
        windows.append({
            "start_s": (lower - start) / 1e9, "end_s": (upper - start) / 1e9, "requests": len(batch),
            "output_tokens": tokens, "completion_tps": tokens * 1e9 / (upper - lower) if tokens is not None else None,
            "tpot_ms": sum(ms for ms, _ in complete) / sum(n for _, n in complete) if complete else None,
            "tpot_requests": len(complete), "tpot_output_tokens": sum(n for _, n in complete),
            "telemetry": [{"metric": name, "domain": domain, "unit": unit, "mean": fmean(values),
                           "min": min(values), "max": max(values), "samples": len(values)}
                          for (name, domain, unit), values in sorted(series.items())],
        })
    return {"schema_version": 1, "run_id": manifest.run_id, "duration_s": (timing["deadline_ns"] - start) / 1e9,
            "overrun_s": (finished - timing["deadline_ns"]) / 1e9, "windows": windows}


def sustained(archive: Path, branch: str, *, execute=False):
    archive = archive.resolve()
    lock, spec, confirmed, reference = _confirmed_inputs(archive, branch)
    settings = lock["provenance"]
    profile = spec.profiles[confirmed.spec.profile]
    collectors = {key: item for key, item in spec.collectors.items() if item.name in {
        "amd_smi", "native_timing", "package_power"
    }}
    for key, item in collectors.items():
        if item.name in {"amd_smi", "package_power"}:
            collectors[key] = item.model_copy(update={"settings": {**item.settings, "interval_s": 1.0}})
    run = confirmed.spec.model_copy(update={
        "profile": "sustained", "contributes_to_comparison": False, "repeat": 0,
        "collectors": (*collectors, "sustained_sensors"), "workload": profile.workload,
    })
    destination = archive / "sustained" / branch
    plan = {"branch": branch, "duration_s": DURATION_S, "window_s": WINDOW_S,
            "confirmation_manifest": str(reference), "confirmation_sha256": hashlib.sha256(reference.read_bytes()).hexdigest(),
            "dataset_fingerprint": confirmed.dataset.fingerprint, "run": run.model_dump(mode="json"),
            "collector_settings": {key: item.model_dump(mode="json") for key, item in collectors.items()},
            "destination": str(destination)}
    if not execute:
        return plan
    base = Path(settings["config_base"])
    registry = default_registry()
    workload = spec.dataset if run.workload == "default" else spec.workloads[run.workload]
    dataset, samples = registry.create("dataset", workload, base).snapshot()
    if dataset != confirmed.dataset:
        raise ValueError("The sustained workload differs from the archived speed workload")
    runtime = registry.create("runtime", spec.runtimes[run.parameters["runtime"]], base)
    _, launch = runtime._inputs(run.parameters)
    if runtime._build_metadata(launch.binary) != confirmed.runtime.get("build"):
        raise ValueError("Runtime build differs from the measured confirmation")
    active = {}
    pci = None
    for key, item in collectors.items():
        if item.name == "package_power":
            pci = item.settings.get("apu_pci_address")
        active[key] = registry.create("collector", item, base)
    active["sustained_sensors"] = SustainedSensors(pci)
    with _hardware_lock(archive.parent):
        hardware = hardware_info()
        archived_kernel = confirmed.hardware.get("kernel")
        if hardware.get("kernel") != archived_kernel:
            raise ValueError(f"Sustained assessment kernel mismatch (archived {archived_kernel}, current {hardware.get('kernel')})")
        if hardware != confirmed.hardware or measure_host_policy() != settings.get("host_policy"):
            raise ValueError("Host or power policy differs from the archived confirmation")
        temperatures = thermal_start_c()
        if any(name not in temperatures or temperatures[name] > limit for name, limit in spec.thermal_start_max_c.items()):
            raise ValueError(f"Sustained assessment starting temperatures exceed the pinned policy: {temperatures}")
        store = ResultStore(destination.parent, destination.name)
        with store.exclusive():
            manifest = execute_run(run, store, dataset, samples, runtime, active, simulated=False,
                                   start_conditions={"temperatures_c": temperatures, "sustained_plan": plan},
                                   request_duration_s=DURATION_S)
            run_dir = store.runs_dir / manifest.run_id
            if manifest.status != "COMPLETED":
                raise RuntimeError(f"Sustained run {manifest.run_id} {manifest.status}: {manifest.error}")
            report = summarize_run(run_dir, manifest)
            write_atomic(run_dir / "sustained_summary.json", json.dumps(report, indent=2) + "\n")
    return plan | {"report": str(run_dir / "sustained_summary.json")}
