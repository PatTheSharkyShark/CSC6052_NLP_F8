from hashlib import sha256
import json
from pathlib import Path

import pyarrow.parquet as parquet
from pydantic import Field

from edgellm.core.planner import fingerprint
from edgellm.core.schema import DatasetManifest, Record, TaskSample


class MobileInput(Record):
    repo: str
    revision: str
    path: Path
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    ids: tuple[int, ...] = Field(min_length=1)


class MobileSettings(Record):
    tinymmlu: MobileInput
    ifeval: MobileInput
    tinymmlu_answer_only: bool = False


class MobileDataset:
    def __init__(self, settings: MobileSettings, base: Path):
        self.settings = settings
        self.base = base

    def rejection(self, parameters: dict) -> str | None:
        return None

    def _source(self, config: MobileInput) -> Path:
        path = (self.base / config.path).resolve()
        if sha256(path.read_bytes()).hexdigest() != config.sha256:
            raise ValueError(f"Dataset SHA-256 mismatch: {path}")
        if len(set(config.ids)) != len(config.ids):
            raise ValueError(f"Duplicate sample IDs: {path}")
        return path

    @staticmethod
    def _sample(config: MobileInput, kind: str, key: int, prompt: str, task: str, reference: dict):
        if not prompt.strip():
            raise ValueError(f"Empty prompt: {kind}/{key}")
        return TaskSample(
            sample_id=f"mobile/{kind}/{key}", task=task, scorer=kind,
            source={"dataset": config.repo, "revision": config.revision, "original_id": str(key)},
            input={"messages": [{"role": "user", "content": prompt}]}, reference=reference,
        )

    def snapshot(self):
        tiny, instructions = self.settings.tinymmlu, self.settings.ifeval
        tiny_path = self._source(tiny)
        instruction_path = self._source(instructions)
        table = parquet.read_table(tiny_path, columns=["input_formatted", "question", "choices", "answer"])
        samples = []
        for index in tiny.ids:
            if not 0 <= index < table.num_rows:
                raise ValueError(f"TinyMMLU row out of range: {index}")
            row = table.slice(index, 1).to_pylist()[0]
            sample = self._sample(
                tiny, "tinymmlu", index, row["input_formatted"], "multiple_choice_qa", {"choice": "ABCD"[row["answer"]]},
            )
            if self.settings.tinymmlu_answer_only:
                choices = "\n".join(f"{letter}. {choice}" for letter, choice in zip("ABCD", row["choices"]))
                sample = sample.model_copy(update={"input": {"messages": [
                    {"role": "system", "content": "Answer the final multiple choice question with only its letter (A, B, C, or D)."},
                    {"role": "user", "content": f"{row['question']}\n{choices}\nAnswer:"},
                ]}})
            samples.append(sample)
        rows = {}
        with instruction_path.open(encoding="utf-8") as stream:
            for row in map(json.loads, stream):
                if row["key"] in rows:
                    raise ValueError(f"Duplicate IFEval key: {row['key']}")
                rows[row["key"]] = row
        for key in instructions.ids:
            if key not in rows:
                raise ValueError(f"IFEval key not found: {key}")
            row = rows[key]
            samples.append(self._sample(
                instructions, "ifeval", key, row["prompt"], "instruction_following",
                {"instruction_ids": row["instruction_id_list"], "kwargs": row["kwargs"]},
            ))
        lineage = {
            "inputs": [config.model_dump(mode="json", exclude={"path"}) for config in (tiny, instructions)],
            "tinymmlu_template": "zero_shot_choice_letter_v1" if self.settings.tinymmlu_answer_only else "upstream_formatted",
        }
        return DatasetManifest(
            source="TinyMMLU+IFEval", revision=f"{tiny.revision}/{instructions.revision}", split="test",
            fingerprint=fingerprint(lineage), sample_ids=tuple(sample.sample_id for sample in samples),
            source_mode="mlperf_derived_subset",
        ), tuple(samples)
