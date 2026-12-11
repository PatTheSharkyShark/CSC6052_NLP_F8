"""Read Linux host sensors through the same sampler used by sustained tests."""
import json
import re
import threading
import time
from pathlib import Path
from statistics import fmean

from pydantic import Field

from edgellm.core.capability import thermal_start_c
from edgellm.core.schema import Record, TelemetrySample


class LinuxSensorSettings(Record):
    pci_address: str | None = Field(default=None, pattern=r"^[0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]$")
    interval_s: float = Field(default=1.0, gt=0)
    host_cpu_activity: bool = False


class LinuxSensors:
    """Sample the same temperatures used by the scheduler plus readable clocks."""

    benchmark_safe = False
    optional = True

    def __init__(self, settings, base=None):
        self.settings = settings
        pci = settings.pci_address
        self.device = Path("/sys/bus/pci/devices") / pci if pci else None

    def probe(self):
        metrics = sorted(name for name, _ in self._read_sensors())
        if self.settings.host_cpu_activity and self._cpu_times() is not None:
            metrics.append("host_cpu_activity")
        if not metrics:
            raise ValueError("No readable Linux host sensors")
        return {"source": "sysfs_and_procfs", "metrics": metrics, "interval_s": self.settings.interval_s}

    def prepare(self, run, directory):
        self.directory = directory
        self.previous_cpu = None
        self.done = threading.Event()
        self.samples = []

    def start(self):
        self.worker = threading.Thread(target=self._collect, name="linux-sensors", daemon=True)
        self.worker.start()

    def _collect(self):
        while not self.done.is_set():
            stamp = time.monotonic_ns()
            for name, value in self._read_sensors():
                self.samples.append(TelemetrySample(
                    name=name, timestamp_ns=stamp, clock="monotonic", source="sysfs",
                    value=value, unit="°C" if name.endswith("_temp") else "MHz", domain=name,
                ))
            if self.settings.host_cpu_activity and (current := self._cpu_times()) is not None:
                if self.previous_cpu:
                    elapsed = current[0] - self.previous_cpu[0]
                    active = current[1] - self.previous_cpu[1]
                    if elapsed > 0 and 0 <= active <= elapsed:
                        self.samples.append(TelemetrySample(
                            name="host_cpu_activity", timestamp_ns=stamp, clock="monotonic",
                            source="procfs", value=100 * active / elapsed, unit="%", domain="whole_host_cpu",
                        ))
                self.previous_cpu = current
            self.done.wait(self.settings.interval_s)

    @staticmethod
    def _cpu_times():
        try:
            with Path("/proc/stat").open() as stream:
                cpu, *fields = stream.readline().split()
            values = [int(value) for value in fields[:8]]
        except (ValueError, OSError):
            return None
        if cpu != "cpu" or len(values) < 5:
            return None
        total = sum(values)
        return total, total - values[3] - values[4]

    def _read_sensors(self):
        try:
            yield from ((name + "_temp", value) for name, value in thermal_start_c().items())
        except (ValueError, OSError):
            pass
        frequencies = []
        for path in Path("/sys/devices/system/cpu/cpufreq").glob("policy*/scaling_cur_freq"):
            try:
                frequencies.append(int(path.read_text()) / 1000)
            except (ValueError, OSError):
                continue
        if frequencies:
            yield "cpu_policy_mean_clock", fmean(frequencies)
        if self.device:
            try:
                table = (self.device / "pp_dpm_sclk").read_text()
                current = re.search(r"(\d+)\s*Mhz\s*\*", table, re.IGNORECASE)
                if current:
                    yield "gpu_selected_dpm_clock", int(current.group(1))
            except OSError:
                pass

    def observe(self, output):
        pass

    def stop(self):
        self.done.set()
        self.worker.join()
        return tuple(self.samples)

    def validate_artifacts(self):
        metrics = sorted({sample.name for sample in self.samples})
        receipt = {"availability": "AVAILABLE" if metrics else "UNAVAILABLE", "metrics": metrics,
                   "reason": None if metrics else "No readable Linux sensors sampled"}
        (self.directory / "collector.json").write_text(json.dumps(receipt, indent=2) + "\n")
