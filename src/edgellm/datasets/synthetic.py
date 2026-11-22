from edgellm.core.planner import fingerprint
from edgellm.core.schema import DatasetManifest, TaskSample


class SyntheticDataset:
    def rejection(self, parameters: dict) -> str | None:
        return None

    def snapshot(self):
        sample = TaskSample(
            sample_id="synthetic/0", source={"dataset": "synthetic", "original_id": "0"},
            input={"messages": [{"role": "user", "content": "Which answer is the letter A? A. A B. B"}]},
            reference={"choice": "A"},
        )
        return DatasetManifest(
            source="synthetic", revision="1", split="test",
            fingerprint=fingerprint(sample.model_dump(mode="json")),
            sample_ids=(sample.sample_id,), source_mode="synthetic",
        ), (sample,)
