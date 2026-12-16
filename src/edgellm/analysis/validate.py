from edgellm.analysis.metrics import RunEvidence
from edgellm.core.planner import fingerprint
from edgellm.core.schema import NormalizedObservation


def validate_evidence(evidence: RunEvidence) -> None:
    manifest = evidence.manifest
    if manifest.status != "COMPLETED" or manifest.dataset is None:
        raise ValueError("Analysis requires a complete run and dataset manifest")
    expected = manifest.dataset.sample_ids
    if len(set(expected)) != len(expected) or tuple(item.sample_id for item in evidence.outputs) != expected:
        raise ValueError("Output sample IDs do not match the ordered dataset snapshot")
    events = evidence.events
    if not events or events[0].event != "RUN_START" or events[-1].event != "RUN_END":
        raise ValueError("Missing run boundary events")
    requests = []
    monotonic = -1
    for event in events:
        if event.run_id != manifest.run_id:
            raise ValueError("An event belongs to a different run")
        if event.clock == "monotonic":
            if event.timestamp_ns < monotonic:
                raise ValueError("Monotonic events are out of order")
            monotonic = event.timestamp_ns
        if event.event in {"REQUEST_START", "REQUEST_END"}:
            if event.clock != "monotonic" or event.source != "runner":
                raise ValueError("Request boundaries require the runner's monotonic clock")
            requests.append((event.sample_id, event.event))
    if requests != [(sample, event) for sample in expected for event in ("REQUEST_START", "REQUEST_END")]:
        raise ValueError("Measured requests do not match the dataset snapshot")


def signature(observation: NormalizedObservation) -> tuple[str, str, str, str]:
    if not all((observation.unit, observation.scope, observation.domain, observation.method, observation.source)):
        raise ValueError(f"Incomplete provenance for metric {observation.metric}")
    return observation.unit, observation.scope, observation.domain, observation.method


def partition(evidence: RunEvidence) -> str:
    manifest = evidence.manifest
    return fingerprint({
        "dataset": manifest.dataset.model_dump(mode="json"), "hardware": manifest.hardware,
        "model_id": manifest.runtime.get("model_id"), "model_revision": manifest.runtime.get("model_revision"),
        "profile": manifest.spec.profile, "simulated": manifest.simulated,
        "protocol": manifest.runtime.get("protocol"),
    })


def stream_partition(evidence, spec):
    """Bind a shared timing cohort to every configured artifact, including the active revision."""
    manifest = evidence.manifest
    params, meta = manifest.spec.parameters, manifest.runtime
    runtime = spec.runtimes[params["runtime"]]
    settings = runtime.settings
    if runtime.name == "llama_cpp":
        model = settings["models"][params["quantization"]]
        if (meta.get("model_revision") != model["revision"]
                or meta.get("model_artifact", {}).get("sha256") != model["sha256"]
                or meta.get("protocol") != "single_stream_chat_no_prompt_cache_v1"):
            raise ValueError("Unpinned GGUF stream")
    elif (meta.get("adapter") != runtime.name or meta.get("files") != settings["files"]
          or meta.get("model_revision") != settings["revision"]):
        raise ValueError("Unpinned stream snapshot")
    if meta.get("model_id") != "Qwen/Qwen3.5-2B":
        raise ValueError("Unexpected stream comparison model")
    return fingerprint({
        "protocol": "client_stream_delivery_v1", "model_id": meta["model_id"],
        "runtime_pins": {key: value.model_dump(mode="json") for key, value in spec.runtimes.items()},
        "dataset": manifest.dataset.model_dump(mode="json"), "hardware": manifest.hardware,
        "profile": manifest.spec.profile, "simulated": manifest.simulated,
    })
