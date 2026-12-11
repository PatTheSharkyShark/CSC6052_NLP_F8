import json

from edgellm.analysis.metrics import RunEvidence
from edgellm.core.schema import InferenceOutput, NormalizedObservation, RuntimeEvent, TelemetrySample

_CANONICAL_UNITS = {
    "s": ("ms", 1000), "us": ("ms", 0.001), "ns": ("ms", 0.000001),
    "mJ": ("J", 0.001), "KiB": ("B", 1024), "MiB": ("B", 1024**2),
    "%": ("ratio", 0.01),
}


def normalize(observation: NormalizedObservation) -> NormalizedObservation:
    unit, factor = _CANONICAL_UNITS.get(observation.unit, (observation.unit, 1))
    value = observation.value
    return NormalizedObservation.model_validate({
        **observation.model_dump(), "unit": unit, "value": value * factor if value is not None else None,
    })


def load_evidence(store, manifest, directory=None) -> RunEvidence:
    directory = directory or store.runs_dir / manifest.run_id

    def records(contract, name):
        with (directory / name).open(encoding="utf-8") as stream:
            return tuple(contract.model_validate(json.loads(line)) for line in stream)

    return RunEvidence(
        manifest=manifest,
        outputs=records(InferenceOutput, "outputs.jsonl"),
        events=records(RuntimeEvent, "events.jsonl"),
        telemetry=records(TelemetrySample, "telemetry.jsonl"),
        raw_dir=directory,
    )
