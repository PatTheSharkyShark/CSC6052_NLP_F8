"""Record the effective, frozen comparison settings without copying Advisor credentials."""
import hashlib
import json
import sys
from pathlib import Path

import yaml

root = Path(sys.argv[1])
snapshot = json.loads((root / "round0_snapshot.json").read_text())
arm = root / "llm_guided_search" / root.name
raw = (arm / "experiment.yaml").read_bytes()
spec = yaml.safe_load(raw)["experiment"]
settings = spec["search"]["settings"]
assert not spec["simulated"]
assert settings["max_rounds"] == settings["round_size"] == 2
assert snapshot["legal_pool_size"] == 1728 and len(snapshot["seed_ids"]) == 9
weights = spec["goal"]["weighted_ranking"]
assert [weights[f"{metric}_weight"] for metric in ("pass_rate", "tpot", "ttft", "energy")] == [.7, .15, .05, .1]
print(json.dumps({
    "archive": str(root), "manifest_sha256": hashlib.sha256(raw).hexdigest(),
    "legal_pool_sha256": snapshot["legal_pool_sha256"], "legal_pool_size": snapshot["legal_pool_size"],
    "round0_seeds": snapshot["seed_ids"], "goal": spec["goal"],
    "profiles": {name: {key: value for key, value in profile.items() if key in ("repeats", "warmups", "schedule")}
                 for name, profile in spec["profiles"].items()},
    "followup_round_limit": settings["max_rounds"], "anchor_limit_per_round": settings["round_size"],
}, indent=2))
