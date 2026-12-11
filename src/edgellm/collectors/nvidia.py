"""Optional NVIDIA device telemetry, scoped to the configured physical device."""
import csv
import json
import math
import subprocess
import threading
import time

from pydantic import Field

from edgellm.core.schema import Record, TelemetrySample


class NvidiaSettings(Record):
    binary: str = "nvidia-smi"
    device: str = "0"
    interval_s: float = Field(default=1, gt=0)


FIELDS = {
    "utilization.gpu": ("gpu_activity", "%", 1),
    "memory.used": ("device_memory_used", "B", 1024 ** 2),
    "power.draw": ("gpu_power", "W", 1),
    "temperature.gpu": ("gpu_temperature", "°C", 1),
    "clocks.sm": ("gpu_sm_clock", "MHz", 1),
}


class NvidiaTelemetry:
    benchmark_safe = False
    optional = True

    def __init__(self, settings, base):
        self.settings = settings
        binary = settings.binary
        self.binary = str(base / binary) if "/" in binary else binary

    def _read(self):
        fields = "uuid," + ",".join(FIELDS)
        response = subprocess.run(
            [self.binary, "--id", self.settings.device, f"--query-gpu={fields}", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, check=True, timeout=4,
        )
        rows = list(csv.reader(response.stdout.splitlines(), skipinitialspace=True))
        if len(rows) != 1 or len(rows[0]) != 1 + len(FIELDS) or not rows[0][0].startswith("GPU-"):
            raise ValueError("nvidia-smi did not resolve a single physical GPU")
        return rows[0]

    def probe(self):
        uuid, *_ = self._read()
        return {"source": "nvidia_smi", "device": self.settings.device, "uuid": uuid,
                "interval_s": self.settings.interval_s}

    def prepare(self, run, directory):
        self.directory = directory
        self.active = run.parameters.get("backend") == "cuda"
        self.done = threading.Event()
        self.thread = None
        self.samples = []
        self.reason = None if self.active else "NVIDIA telemetry is configured for CUDA"

    def _collect(self):
        while not self.done.is_set():
            stamp = time.monotonic_ns()
            try:
                uuid, *values = self._read()
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                self.reason = str(error)
                return
            for (name, unit, multiplier), value in zip(FIELDS.values(), values, strict=True):
                try:
                    numeric = float(value) * multiplier
                except ValueError:
                    continue
                if math.isfinite(numeric):
                    self.samples.append(TelemetrySample(name=name, timestamp_ns=stamp, clock="monotonic",
                                                        source="nvidia_smi", value=numeric, unit=unit, domain=uuid))
            self.done.wait(self.settings.interval_s)

    def start(self):
        if self.active:
            self.thread = threading.Thread(target=self._collect, name="nvidia-smi", daemon=True)
            self.thread.start()

    def observe(self, output):
        pass

    def stop(self):
        self.done.set()
        if self.thread is not None:
            self.thread.join()
        return tuple(self.samples)

    def validate_artifacts(self):
        receipt = {"availability": "AVAILABLE" if self.samples else "UNAVAILABLE",
                   "source": "nvidia_smi", "device": self.settings.device, "samples": len(self.samples),
                   "reason": self.reason or (None if self.samples else "No supported NVIDIA metrics sampled")}
        (self.directory / "collector.json").write_text(json.dumps(receipt, indent=2) + "\n")
