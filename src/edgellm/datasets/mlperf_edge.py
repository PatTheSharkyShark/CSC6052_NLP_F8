import hashlib
import json
import re
from pathlib import Path

import pyarrow.parquet as parquet
import yaml
from pydantic import Field

from edgellm.core.planner import fingerprint
from edgellm.core.schema import DatasetManifest, Record, TaskSample


class PinnedSource(Record):
    repo: str
    revision: str
    path: Path
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    def read(self, base: Path) -> Path:
        path = base / self.path
        with path.open("rb") as file:
            digest = hashlib.sha256()
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != self.sha256:
            raise ValueError(f"Dataset hash mismatch: {path}")
        return path


class WorkloadManifest(Record):
    sources: dict[str, PinnedSource]
    splits: dict[str, dict[str, tuple[str | int, ...]]]
    vision_unavailable_reason: str
    image: dict[str, str]


class CompositeSettings(Record):
    manifest: Path
    split: str
    sample_ids: tuple[str, ...] = ()


def _rows(path: Path, key: str, selected) -> dict:
    wanted = set(selected)
    pattern = re.compile(r'^\s*\{\s*"' + re.escape(key) + r'"\s*:\s*("(?:[^"\\]|\\.)*"|\d+)')
    rows = {}
    with path.open(encoding="utf-8") as file:
        for line in file:
            match = pattern.match(line)
            if match is None:
                raise ValueError(f"Unexpected first key in pinned JSONL source: {path}")
            identifier = json.loads(match[1])
            if identifier in wanted:
                rows[identifier] = json.loads(line)
    return rows


class MLPerfDerivedDataset:
    def __init__(self, settings: CompositeSettings, base: Path):
        self.settings = settings
        self.path = (base / settings.manifest).resolve()

    def rejection(self, parameters: dict) -> str | None:
        return None

    def _plan(self):
        config = WorkloadManifest.model_validate(yaml.safe_load(self.path.read_text()))
        split = self.settings.split
        identifiers = config.splits[split]
        if self.settings.sample_ids:
            wanted = set(self.settings.sample_ids)
            available = {f"{kind}/{key}" for kind, keys in identifiers.items() for key in keys}
            if len(wanted) != len(self.settings.sample_ids) or not wanted <= available:
                raise ValueError("Requested sample IDs must be distinct members of the pinned split")
            identifiers = {
                kind: tuple(key for key in keys if f"{kind}/{key}" in wanted)
                for kind, keys in identifiers.items() if any(f"{kind}/{key}" in wanted for key in keys)
            }
        other = {f"{kind}/{key}" for name, ids in config.splits.items() if name != split for kind, keys in ids.items() for key in keys}
        selected = [f"{kind}/{key}" for kind, keys in identifiers.items() for key in keys]
        if len(set(selected)) != len(selected) or set(selected) & other:
            raise ValueError("Quality split contains duplicates or overlaps another split")
        unavailable = {f"image/{key}": config.vision_unavailable_reason for key in identifiers.get("image", ())}
        lineage = {
            "sources": {name: value.model_dump(mode="json", exclude={"path"}) for name, value in config.sources.items()},
            "ids": identifiers, "image": config.image if unavailable else {}, "template": "feedback_quality_v1",
        }
        manifest = DatasetManifest(
            source="mlperf_derived_50", revision="feedback_quality_v1", split=split,
            fingerprint=fingerprint(lineage), sample_ids=tuple(key for key in selected if key not in unavailable),
            source_mode="mlperf_derived_subset", unavailable=unavailable,
        )
        return config, identifiers, manifest

    def manifest(self):
        return self._plan()[2]

    def snapshot(self):
        config, identifiers, manifest = self._plan()
        paths = {kind: source.read(self.path.parent) for kind, source in config.sources.items()}
        image = self.path.parent / config.image["path"]
        if hashlib.sha256(image.read_bytes()).hexdigest() != config.image["sha256"]:
            raise ValueError(f"Supplementary image hash mismatch: {image}")
        tiny_table = parquet.read_table(paths["tinymmlu"], columns=["question", "choices", "answer"])
        tiny_ids = identifiers.get("tinymmlu", ())
        tiny = dict(zip(tiny_ids, tiny_table.take(list(tiny_ids)).to_pylist()))
        cnn_ids = identifiers.get("summarization", ())
        cnn = {}
        if cnn_ids:
            rows = parquet.read_table(
                paths["summarization"], columns=["id", "article", "highlights"],
                filters=[("id", "in", list(cnn_ids))],
            ).to_pylist()
            cnn = {row["id"]: row for row in rows}
        instructions = _rows(paths["ifeval"], "key", identifiers.get("ifeval", ()))
        functions = _rows(paths["bfcl"], "id", identifiers.get("bfcl", ()))
        answers = _rows(paths["bfcl_answers"], "id", identifiers.get("bfcl", ()))
        samples = []
        for kind, keys in identifiers.items():
            for key in keys:
                if kind == "image":
                    continue
                if kind == "tinymmlu":
                    row = tiny[key]
                    choices = "\n".join(f"{a}. {b}" for a, b in zip("ABCD", row["choices"]))
                    prompt = f"Answer with just the option letter.\n{row['question']}\n{choices}\nAnswer:"
                    reference = {"choice": "ABCD"[row["answer"]]}
                elif kind == "summarization":
                    row = cnn[key]
                    prompt = "Summarize the following news article in three concise sentences.\n\n" + row["article"]
                    reference = {"summary": row["highlights"]}
                elif kind == "ifeval":
                    row = instructions[key]
                    prompt = row["prompt"]
                    reference = {"instruction_ids": row["instruction_id_list"], "kwargs": row["kwargs"]}
                elif kind == "bfcl":
                    row = functions[key]
                    tools = json.dumps(row["function"], ensure_ascii=False, separators=(",", ":"))
                    prompt = (
                        'Choose the function and return only a JSON object with "name" and "arguments". '
                        f"Use the exact name and argument types.\nTools: {tools}\n"
                        + row["question"][0][0]["content"]
                    )
                    reference = {"calls": answers[key]["ground_truth"]}
                else:
                    raise ValueError(f"Unsupported task category: {kind}")
                source = config.sources[kind]
                samples.append(TaskSample(
                    sample_id=f"{kind}/{key}", task=kind, scorer=kind,
                    source={"dataset": source.repo, "revision": source.revision, "original_id": str(key)},
                    input={"messages": [{"role": "user", "content": prompt}]}, reference=reference,
                ))
        return manifest, tuple(samples)


class SpeedSettings(Record):
    prompt: Path
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_tokens: int = Field(gt=0)


class ControlledSpeedDataset:
    def __init__(self, settings: SpeedSettings, base: Path):
        self.settings = settings
        self.base = base

    def rejection(self, parameters: dict) -> str | None:
        return None

    def snapshot(self):
        raw = (self.base / self.settings.prompt).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != self.settings.sha256:
            raise ValueError("Controlled speed prompt hash mismatch")
        sample = TaskSample(
            sample_id="speed/512-v1", task="speed", scorer="",
            source={"dataset": "controlled_speed", "target_input_tokens": str(self.settings.input_tokens)},
            input={"messages": [{"role": "user", "content": raw.decode("utf-8")}]}, reference={},
        )
        return DatasetManifest(
            source="controlled_speed", revision="1", split="benchmark", fingerprint=digest,
            source_mode="fixed_token_workload", sample_ids=(sample.sample_id,),
        ), (sample,)
