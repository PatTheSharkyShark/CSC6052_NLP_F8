import json
import subprocess
import threading
import time
from pathlib import Path

from pydantic import Field

from edgellm.core.schema import Record, TelemetrySample


class AMDSMISettings(Record):
    binary: str = "amd-smi"
    gpu: int = Field(default=0, ge=0)
    interval_s: float = Field(default=0.25, gt=0)


class AMDSMICollector:
    benchmark_safe = False

    def __init__(self, settings: AMDSMISettings, base: Path):
        self.settings = settings
        self.base = base
        self._thread = None

    def prepare(self, run, directory):
        self.path = directory / "samples.jsonl"
        self.samples = []
        self._error = None
        self._done = threading.Event()

    def _query(self, *args):
        binary = self.settings.binary
        if "/" in binary:
            binary = str(self.base / binary)
        result = subprocess.run(
            [binary, *args, "--gpu", str(self.settings.gpu), "--json"],
            capture_output=True, text=True, check=True, timeout=4,
        )
        return json.loads(result.stdout)

    def probe(self) -> dict:
        usage = self._query("metric", "--usage")
        if not usage.get("gpu_data"):
            raise ValueError("AMD SMI reported no GPU data")
        return {"source": "amd_smi", "gpu": self.settings.gpu, "interval_s": self.settings.interval_s}

    def _collect(self):
        try:
            with self.path.open("x", encoding="utf-8") as trace:
                while not self._done.is_set():
                    sample_time = time.monotonic_ns()
                    usage = self._query("metric", "--usage")
                    processes = self._query("process")
                    evidence = {
                        "timestamp_ns": sample_time, "finished_ns": time.monotonic_ns(),
                        "clock": "monotonic", "usage": usage, "processes": processes,
                    }
                    trace.write(json.dumps(evidence) + "\n")
                    trace.flush()
                    for gpu in usage.get("gpu_data", []):
                        gfx = gpu.get("usage", {}).get("gfx_activity", {})
                        if isinstance(gfx, dict) and isinstance(gfx.get("value"), (int, float)):
                            self.samples.append(TelemetrySample(
                                name="gpu_activity", timestamp_ns=sample_time, clock="monotonic",
                                source="amd_smi", value=gfx["value"], unit="%", domain=f"amd_gpu_{gpu['gpu']}",
                            ))
                    self._done.wait(self.settings.interval_s)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self._error = error

    def start(self):
        self._thread = threading.Thread(target=self._collect, name="amd-smi-sampler", daemon=True)
        self._thread.start()

    def observe(self, output):
        pass

    def stop(self):
        if self._thread is not None:
            self._done.set()
            self._thread.join()
            self._thread = None
        if self._error is not None:
            raise RuntimeError(f"AMD SMI collection failed: {self._error}") from self._error
        if not self.samples:
            raise RuntimeError("AMD SMI collected no GPU activity samples")
        return tuple(self.samples)
