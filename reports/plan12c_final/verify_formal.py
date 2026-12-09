"""Resolve and inspect the formal freeze candidate without starting inference."""
from pathlib import Path
from edgellm.core.schema import ExperimentSpec
from edgellm.experiment import Experiment
from edgellm.explorer.map_elites import MapElitesSettings

path = Path("configs/experiments/feedback_12c_final_formal.yaml").resolve()
spec = ExperimentSpec.from_file(path)
reference = ExperimentSpec.from_file(path.with_name("feedback_10_weighted.yaml"))
for key in ("matrix", "goal", "profiles", "fixed", "dataset", "workloads", "runtimes"):
    assert getattr(spec, key) == getattr(reference, key), key
settings = MapElitesSettings.model_validate(spec.search.settings)
assert (settings.advisor.context_capacity_tokens, settings.advisor.max_output_tokens) == (65536,4096)
assert settings.advisor.yarn_original_context_tokens == 32768
assert (spec.fixed["context_capacity_tokens"],spec.fixed["max_output_tokens"]) == (32768,256)
assert (settings.round_size,settings.max_rounds,spec.candidate_budget) == (2,2,27)
app = Experiment(spec, path.parent)
manifest, samples = app.dataset.snapshot()
assert len(samples) == 39
plan = app.plan()
assert plan["legal_configurations"] == 1728 and len(plan["round0"]) == 9
print("development questions",len(samples),"split hash",manifest.fingerprint)
for name, profile in spec.profiles.items():
    print(name, profile.schedule, profile.warmups, profile.repeats, profile.workload)
print("legal",plan["legal_configurations"],"shared seeds",len(plan["round0"]),"max novel per arm",settings.max_rounds*9)
