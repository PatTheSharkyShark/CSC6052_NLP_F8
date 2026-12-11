import hashlib
import os
import platform
import shutil
import subprocess
from pathlib import Path

from edgellm.core.schema import AxisValue
from edgellm.datasets.base import DatasetProvider
from edgellm.runtimes.base import RuntimeAdapter


def hardware_info() -> dict:
    info = {
        "machine": platform.machine(), "system": platform.system(), "kernel": platform.release(),
        "logical_cpus": os.cpu_count(),
    }
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        for line in cpuinfo.read_text().splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "model name":
                info["cpu_model"] = value.strip()
                break
    machine_id = Path("/etc/machine-id")
    if machine_id.is_file():
        info["host_fingerprint"] = hashlib.sha256(machine_id.read_bytes().strip()).hexdigest()
    return info


def measure_host_policy() -> dict:
    cpufreq = Path("/sys/devices/system/cpu/cpufreq")
    drm = Path("/sys/class/drm")
    policy = {
        "kernel": platform.release(),
        "cpu_governors": sorted({item.read_text().strip() for item in cpufreq.glob("policy*/scaling_governor")}),
        "cpu_scaling_drivers": sorted({item.read_text().strip() for item in cpufreq.glob("policy*/scaling_driver")}),
        "gpu_power_modes": {
            item.parent.parent.name: item.read_text().strip() for item in drm.glob("card*/device/power_dpm_force_performance_level")
        },
        "gpu_driver": {
            item.parent.parent.name: item.resolve().name for item in drm.glob("card*/device/driver")
        },
    }
    if binary := shutil.which("powerprofilesctl"):
        result = subprocess.run([binary, "get"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            policy["power_profile"] = result.stdout.strip()
    return policy


def thermal_start_c() -> dict[str, float]:
    temperatures = {}
    for name in Path("/sys/class/hwmon").glob("hwmon*/name"):
        driver = name.read_text().strip()
        if driver in {"k10temp", "amdgpu", "coretemp", "zenpower", "k8temp"} and (
                sensor := name.with_name("temp1_input")).is_file():
            temperatures[driver] = max(temperatures.get(driver, 0), int(sensor.read_text()) / 1000)
    return temperatures


class CapabilityResolver:
    def __init__(self, runtimes: dict[str, RuntimeAdapter], dataset: DatasetProvider):
        self.runtimes = runtimes
        self.dataset = dataset

    def rejection(self, parameters: dict[str, AxisValue]) -> str | None:
        runtime = self.runtimes.get(parameters.get("runtime"))
        if runtime is None:
            return f"Runtime is not configured: {parameters.get('runtime')}"
        return runtime.rejection(parameters) or self.dataset.rejection(parameters)
