"""Select two legal configurations and run the existing weighted smoke profiles."""
import argparse
import json
from pathlib import Path

from edgellm.core.schema import ExperimentSpec, PluginSpec
from edgellm.experiment import Experiment

parser = argparse.ArgumentParser()
parser.add_argument("id")
parser.add_argument("--execute", action="store_true")
args = parser.parse_args()
base = Path("configs/experiments").resolve()
original = ExperimentSpec.from_file(base / "feedback_10_weighted_regression.yaml")
axes = {
    "quantization": ("Q4_K_M",), "decoding": ("standard",), "kv_cache_precision": ("f16",),
    "threads": (8,), "batch_size": (512,), "ubatch_size": (128,),
    "gpu_layers": ("all", 12), "flash_attention": (True,),
}
for name, values in axes.items():
    if any(value not in original.matrix[name] for value in values):
        raise ValueError(f"Not an existing axis value: {name}={values}")
profiles = {name: original.profiles[name] for name in ("benchmark", "quality", "deep_profile", "package_energy")}
profiles["deep_profile"] = profiles["deep_profile"].model_copy(update={"schedule": "all"})
collectors = dict(original.collectors)
perf = collectors["cpu_trace"]
collectors["cpu_trace"] = perf.model_copy(update={"settings": {**perf.settings, "process_memory": True}})
spec = ExperimentSpec.model_validate({
    **original.model_dump(), "experiment_id": args.id, "search": PluginSpec(name="grid"),
    "matrix": axes, "profiles": profiles, "collectors": collectors, "candidate_budget": 2,
    "workloads": {"speed": original.workloads["speed"]},
})
experiment = Experiment(spec, base)
space = experiment.plan()
if len(space) != 2 or not all(row["supported"] for row in space):
    raise ValueError(f"Smoke requires two legal candidates: {space}")
print(json.dumps({"execution": args.execute, "candidates": space,
                  "experiment": spec.model_dump(mode="json")}, indent=2), flush=True)
if args.execute:
    directory = Path("results") / args.id
    if directory.exists():
        raise ValueError(f"Choose a fresh smoke experiment ID: {directory}")
    directory, feedback, recommendation = experiment.run()
    print(json.dumps({"archive": str(directory), "trials": [
        {"id": row.candidate_id, "status": row.status, "missing": row.missing}
        for row in feedback.trials
    ], "recommendation": recommendation.status}, indent=2))
    raise SystemExit(any(row.status != "COMPLETED" or row.missing.get("profiles") for row in feedback.trials))
