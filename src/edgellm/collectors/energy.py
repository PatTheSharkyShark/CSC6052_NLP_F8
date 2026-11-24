import json
import threading
import time
from pathlib import Path

from pydantic import Field

from edgellm.core.schema import Record, TelemetrySample


class PackagePowerSettings(Record):
    apu_pci_address: str
    interval_s: float = Field(default=0.05, gt=0)


class PackagePower:
    benchmark_safe = False
    optional = True
    source = "amdgpu_hwmon"
    domain = "apu_package"

    def __init__(self, settings: PackagePowerSettings, base: Path):
        self.settings = settings

    def probe(self):
        # The configured PCI device must be a verified APU on this host.
        device = Path("/sys/bus/pci/devices") / self.settings.apu_pci_address
        sensors = [hwmon / "power1_input" for hwmon in device.glob("hwmon/hwmon*")
                   if (hwmon / "name").read_text().strip() == "amdgpu"
                   and (hwmon / "power1_label").read_text().strip() == "PPT"]
        if len(sensors) != 1 or int(sensors[0].read_text()) <= 0:
            raise ValueError("No readable amdgpu PPT sensor for the configured APU")
        return {"sensor": str(sensors[0]), "domain": self.domain, "source": self.source,
                "apu_pci_address": self.settings.apu_pci_address, "interval_s": self.settings.interval_s}

    def prepare(self, run, directory):
        self.path = directory / "collector.json"
        self.samples = []
        self.done = threading.Event()
        self.worker = None
        self.metadata = {"tool": self.source}
        try:
            self.metadata.update(self.probe(), availability="CONFIGURED")
        except (OSError, ValueError) as error:
            self.metadata.update(availability="UNAVAILABLE", reason=str(error))
        self._write()

    def _write(self):
        self.path.write_text(json.dumps(self.metadata, indent=2) + "\n")

    def _sample(self):
        try:
            start = time.monotonic_ns()
            watts = int(Path(self.metadata["sensor"]).read_text()) / 1_000_000
            end = time.monotonic_ns()
            if watts <= 0:
                raise ValueError("APU package power must be positive")
            self.samples.append(TelemetrySample(
                name="package_power", timestamp_ns=(start + end) // 2, clock="monotonic",
                source=self.source, value=watts, unit="W", domain=self.domain,
            ))
        except (OSError, ValueError) as error:
            self.metadata.update(availability="UNAVAILABLE", reason=str(error))
            return False
        return True

    def _collect(self):
        while not self.done.wait(self.settings.interval_s) and self._sample():
            pass

    def start(self):
        if self.metadata["availability"] == "CONFIGURED" and self._sample():
            self.worker = threading.Thread(target=self._collect, daemon=True)
            self.worker.start()

    def observe(self, output):
        pass

    def stop(self):
        self.done.set()
        if self.worker is not None:
            self.worker.join()
            if self.metadata["availability"] == "CONFIGURED" and self._sample():
                self.metadata["availability"] = "COLLECTED"
        self._write()
        return tuple(self.samples)
