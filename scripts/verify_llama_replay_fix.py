#!/usr/bin/env python3
"""Replay the pinned development prefix through the previously stalled sample."""

import argparse
import json
import tempfile
from pathlib import Path

from edgellm.core.schema import ExperimentSpec
from edgellm.experiment import Experiment


DEFAULT = Path("configs/experiments/feedback_09a_formal.yaml")
SAMPLE_ID = "summarization/4495ba8f3a340d97a9df1476f8a35502bcce1f69"
PARAMETERS = {
    "quantization": "Q8_0", "decoding": "draft_simple", "kv_cache_precision": "q4_0",
    "threads": 16, "batch_size": 1024, "ubatch_size": 512, "gpu_layers": 12, "flash_attention": True,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT)
    args = parser.parse_args()
    config = args.config.resolve()
    spec = ExperimentSpec.from_file(config)
    app = Experiment(spec, config.parent)
    candidate = next(item for item in app.planner.space() if item.supported
                     and item.proposal.parameters == {**spec.fixed, **PARAMETERS})
    run = next(run for run in app.planner.runs(candidate) if run.profile == "quality")
    _, samples = app.dataset.snapshot()
    runtime = app.runtimes[run.parameters["runtime"]]

    with tempfile.TemporaryDirectory(prefix="f8-replay-check-") as directory:
        try:
            metadata = runtime.load_candidate(run, Path(directory))
            for count, sample in enumerate(samples, 1):
                output = runtime.infer(sample, lambda *_: None)
                if sample.sample_id == SAMPLE_ID:
                    print(json.dumps({
                        "sample_id": SAMPLE_ID, "completed_samples": count,
                        "server_build": metadata["build"], "timings": output.native["timings"],
                    }, indent=2))
                    return
        finally:
            runtime.unload()
    raise ValueError("The pinned development dataset does not contain the regression sample")


if __name__ == "__main__":
    main()
