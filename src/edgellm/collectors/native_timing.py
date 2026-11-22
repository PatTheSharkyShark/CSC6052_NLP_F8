from pathlib import Path

from edgellm.core.schema import InferenceOutput, RunSpec, TelemetrySample


class NativeTiming:
    benchmark_safe = True

    def __init__(self):
        self._file = None

    def probe(self) -> dict:
        return {"source": "runtime_native"}

    def prepare(self, run: RunSpec, directory: Path) -> None:
        self._path = directory / "native_timing.jsonl"

    def start(self) -> None:
        self._file = self._path.open("x", encoding="utf-8")

    def observe(self, output: InferenceOutput) -> None:
        self._file.write(output.model_dump_json(exclude={"text"}) + "\n")
        self._file.flush()

    def stop(self) -> tuple[TelemetrySample, ...]:
        if self._file is not None:
            try:
                self._file.close()
            finally:
                self._file = None
        return ()
