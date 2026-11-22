import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from fcntl import flock, LOCK_EX, LOCK_UN
from pathlib import Path
from uuid import uuid4

import yaml

from edgellm.core.schema import Candidate, ExperimentSpec, RunManifest
from edgellm.storage.index import RunIndex


class RunArtifacts:
    def __init__(self, directory: Path):
        directory.mkdir(parents=True, exist_ok=False)
        self.directory = directory
        self.native_dir = directory / "traces" / "native"
        self.native_dir.mkdir(parents=True)
        for name in ("samples_manifest.jsonl", "events.jsonl", "outputs.jsonl", "telemetry.jsonl"):
            (directory / name).touch(exist_ok=False)

    def append(self, name: str, data: dict) -> None:
        with (self.directory / name).open("a", encoding="utf-8") as file:
            file.write(json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n")

    def finalize(self, manifest: dict) -> None:
        encoded = json.dumps(manifest, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        temporary = self.directory / "manifest.json.tmp"
        with temporary.open("x", encoding="utf-8") as file:
            file.write(encoded)
        temporary.rename(self.directory / "manifest.json")


def write_atomic(path: Path, text: str) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("x", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class ResultStore:
    def __init__(self, results_dir: Path, experiment_id: str):
        self.results_dir = results_dir
        self.directory = results_dir / experiment_id
        self.runs_dir = self.directory / "runs"
        self.candidates_dir = self.directory / "candidates"
        self.analysis_dir = self.directory / "analysis"
        for directory in (self.runs_dir, self.candidates_dir, self.analysis_dir):
            directory.mkdir(parents=True, exist_ok=True)
        self.index = RunIndex(self.directory / "runs.sqlite")

    @contextmanager
    def exclusive(self):
        with (self.results_dir / ".scheduler.lock").open("a") as file:
            flock(file, LOCK_EX)
            try:
                self._recover_pending()
                for path in self.runs_dir.glob("*/manifest.json"):
                    self.index.put(RunManifest.model_validate_json(path.read_text(encoding="utf-8")))
                yield
            finally:
                flock(file, LOCK_UN)

    def pin(self, spec: ExperimentSpec, provenance: dict) -> None:
        lock_data = {"experiment": spec.model_dump(mode="json"), "provenance": provenance}
        path = self.directory / "experiment.yaml"
        if path.exists():
            locked = yaml.safe_load(path.read_text(encoding="utf-8"))
            old_provenance = locked["provenance"]
            if "dataset" in old_provenance:
                old_provenance["dataset"].setdefault("unavailable", {})
            if ExperimentSpec.model_validate(locked["experiment"]) != spec or old_provenance != provenance:
                raise ValueError("Experiment inputs changed. Use a new experiment_id.")
        else:
            write_atomic(path, yaml.safe_dump(lock_data, sort_keys=True))

    def register(self, candidate: Candidate) -> None:
        path = self.candidates_dir / f"{candidate.candidate_id}.json"
        if not path.exists():
            write_atomic(path, candidate.model_dump_json(indent=2) + "\n")

    def candidates(self) -> tuple[Candidate, ...]:
        return tuple(
            Candidate.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted(self.candidates_dir.glob("*.json"))
        )

    def record_proposal(self, candidate: Candidate) -> None:
        path = self.directory / "proposals.jsonl"
        if path.exists():
            with path.open(encoding="utf-8") as file:
                if any(json.loads(line)["candidate_id"] == candidate.candidate_id for line in file):
                    return
        with path.open("a", encoding="utf-8") as file:
            file.write(candidate.model_dump_json() + "\n")
            file.flush()
            os.fsync(file.fileno())

    def begin(self, intent: RunManifest) -> RunArtifacts:
        raw = RunArtifacts(self.runs_dir / f".{intent.run_id}.pending")
        write_atomic(raw.directory / "run_intent.json", intent.model_dump_json(indent=2) + "\n")
        return raw

    def _recover_pending(self) -> None:
        for staging in self.runs_dir.glob(".r-*.pending"):
            committed = staging / "manifest.json"
            intent = staging / "run_intent.json"
            if committed.exists():
                manifest = RunManifest.model_validate_json(committed.read_text(encoding="utf-8"))
            elif intent.exists():
                original = RunManifest.model_validate_json(intent.read_text(encoding="utf-8"))
                files = [item.relative_to(staging).as_posix() for item in staging.rglob("*") if item.is_file()]
                manifest = original.model_copy(update={
                    "finished_at": datetime.now(timezone.utc).isoformat(),
                    "artifacts": {name: name for name in sorted(files)},
                    "error": "Recovered unfinished run after scheduler exited",
                })
                write_atomic(committed, manifest.model_dump_json(indent=2) + "\n")
            else:
                continue
            staging.rename(self.runs_dir / manifest.run_id)
            self.index.put(manifest)

    def commit(self, store: RunArtifacts, manifest: RunManifest) -> None:
        store.finalize(manifest.model_dump(mode="json"))
        store.directory.rename(self.runs_dir / manifest.run_id)
        self.index.put(manifest)

    def records(self, run_id: str, name: str) -> list[dict]:
        path = self.runs_dir / run_id / name
        with path.open(encoding="utf-8") as file:
            return [json.loads(line) for line in file]
