import time
from contextlib import ExitStack
from datetime import datetime, timezone
from itertools import cycle
from uuid import uuid4

from edgellm.collectors.base import CollectorAdapter
from edgellm.core.capability import hardware_info
from edgellm.core.schema import DatasetManifest, RunManifest, RunSpec, RuntimeEvent, TaskSample
from edgellm.runtimes.base import RuntimeAdapter
from edgellm.storage.artifacts import ResultStore


def execute_run(
    spec: RunSpec,
    store: ResultStore,
    dataset: DatasetManifest,
    samples: tuple[TaskSample, ...],
    runtime: RuntimeAdapter,
    collectors: dict[str, CollectorAdapter],
    *,
    simulated: bool,
    advisor_active: bool | None = None,
    start_conditions: dict | None = None,
    request_duration_s: int | None = None,
    retain=None,
) -> RunManifest:
    if request_duration_s is not None and (request_duration_s <= 0 or spec.contributes_to_comparison):
        raise ValueError("A sustained run requires positive duration and a diagnostic profile")
    run_id = f"r-{uuid4().hex}"
    started = datetime.now(timezone.utc).isoformat()
    hardware = hardware_info()
    raw = store.begin(RunManifest(
        run_id=run_id, spec=spec, status="INTERRUPTED", started_at=started, finished_at=started,
        simulated=simulated, dataset=dataset, hardware=hardware, advisor_active=advisor_active,
        start_conditions=start_conditions or {},
    ))
    status = "FAILED"
    error = None
    runtime_info = {}
    interrupted = False
    sample_id = None

    def emit(event: str, source: str, payload: dict):
        record = RuntimeEvent(
            run_id=run_id, sample_id=sample_id, event=event, source=source,
            timestamp_ns=time.monotonic_ns(), clock="monotonic", payload=payload,
        )
        raw.append("events.jsonl", record.model_dump(mode="json"))

    def stop_collector(collector: CollectorAdapter):
        for observation in collector.stop():
            raw.append("telemetry.jsonl", observation.model_dump(mode="json"))

    try:
        if not samples:
            raise ValueError("The dataset contains no selected samples")
        requests = tuple(sample.model_copy(update={"reference": {}}) for sample in samples)
        for sample in samples:
            raw.append("samples_manifest.jsonl", sample.model_dump(mode="json", exclude={"input", "reference"}))
        raw.append("events.jsonl", RuntimeEvent(
            run_id=run_id, event="RUN_START", source="runner",
            timestamp_ns=time.monotonic_ns(), clock="monotonic",
        ).model_dump(mode="json"))
        with ExitStack() as cleanup:
            cleanup.callback(runtime.unload)
            prepared, launcher = [], ()
            for name in spec.collectors:
                directory = raw.native_dir / name
                directory.mkdir()
                collector = collectors[name]
                collector.prepare(spec, directory)
                prepared.append(collector)
                prefix = getattr(collector, "launch_prefix", None)
                if prefix is not None:
                    launcher += prefix()
            if advisor_active:
                raise RuntimeError("The local Advisor must stop before the timed SUT starts")
            runtime_info = (
                runtime.load_candidate(spec, raw.native_dir, launcher=launcher)
                if launcher else runtime.load_candidate(spec, raw.native_dir)
            )
            if bool(runtime_info.get("simulated", False)) != simulated:
                raise ValueError("Runtime evidence mode does not match the experiment simulation setting")
            for collector in prepared:
                if runtime_ready := getattr(collector, "runtime_ready", None):
                    runtime_ready(runtime_info)
            for index in range(spec.warmups):
                runtime.infer(requests[index % len(requests)], lambda *_: None)
            with ExitStack() as collection:
                for collector in prepared:
                    collection.callback(stop_collector, collector)
                    collector.start()

                deadline = None
                scheduled = requests
                if request_duration_s is not None:
                    window_start = time.monotonic_ns()
                    deadline = window_start + request_duration_s * 1_000_000_000
                    emit("SUSTAINED_START", "runner", {"start_ns": window_start, "deadline_ns": deadline})
                    scheduled = cycle(requests)
                for ordinal, sample in enumerate(scheduled):
                    if deadline is not None:
                        if time.monotonic_ns() >= deadline:
                            break
                        sample_id = f"{sample.sample_id}.repeat-{ordinal}"
                        emit("SUSTAINED_SAMPLE", "runner", {"sample_id": sample.sample_id})
                        sample = sample.model_copy(update={"sample_id": sample_id})
                    sample_id = sample.sample_id
                    emit("REQUEST_START", "runner", {})
                    output = runtime.infer(sample, emit)
                    emit("REQUEST_END", "runner", {})
                    if output.sample_id != sample_id:
                        raise ValueError("Runtime returned an output for the wrong sample")
                    raw.append("outputs.jsonl", output.model_dump(mode="json"))
                    for collector in prepared:
                        collector.observe(output)
                if deadline is not None:
                    sample_id = None
                    emit("SUSTAINED_END", "runner", {})
        for collector in prepared:
            validate = getattr(collector, "validate_artifacts", None)
            if validate is not None:
                validate()
        status = "COMPLETED"
    except KeyboardInterrupt:
        status, error, interrupted = "INTERRUPTED", "Interrupted by user", True
    except Exception as failure:
        error = f"{type(failure).__name__}: {failure}"

    sample_id = None
    emit("RUN_END", "runner", {"status": status})
    files = {name: name for name in ("samples_manifest.jsonl", "events.jsonl", "outputs.jsonl", "telemetry.jsonl")}
    for path in sorted(raw.native_dir.rglob("*")):
        if path.is_file():
            relative = str(path.relative_to(raw.directory))
            files[relative] = relative
    manifest = RunManifest(
        run_id=run_id, spec=spec, status=status, started_at=started,
        finished_at=datetime.now(timezone.utc).isoformat(), simulated=simulated,
        dataset=dataset, runtime=runtime_info, hardware=hardware, artifacts=files, error=error,
        advisor_active=advisor_active,
        start_conditions=start_conditions or {},
    )
    if retain is not None and manifest.status == "COMPLETED":
        manifest = retain(raw.directory, manifest)
    store.commit(raw, manifest)
    if interrupted:
        raise KeyboardInterrupt
    return manifest
