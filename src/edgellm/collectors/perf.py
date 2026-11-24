import json
import shutil
import signal
import subprocess
from contextlib import suppress

from edgellm.core.schema import Record


class PerfSettings(Record):
    partial_offload: bool = False


class PerfTrace:
    benchmark_safe = False
    executable = "perf"
    backend = "cpu"

    def __init__(self, settings=None, base=None):
        self.settings = settings or PerfSettings()

    def applies(self, parameters):
        layers = parameters.get("gpu_layers", "all")
        return parameters.get("backend") == self.backend or (
            self.settings.partial_offload and type(layers) is int and layers > 0
        )

    def probe(self) -> dict:
        path = shutil.which(self.executable)
        if path is None:
            raise FileNotFoundError(self.executable)
        result = subprocess.run([path, "--version"], check=True, capture_output=True, text=True, timeout=5)
        return {"binary": path, "version": (result.stdout + result.stderr).strip()}

    def prepare(self, run, directory):
        self.directory = directory
        self.metadata = {"backend": run.parameters.get("backend"), "tool": self.executable}
        self.enabled = False
        self._processes = []
        self._attach_pid = None
        if not self.applies(run.parameters):
            self.metadata.update(availability="UNAVAILABLE", reason=f"{self.executable} is configured for {self.backend}"
                                 if not self.settings.partial_offload else "no CPU model-layer placement requested")
        else:
            try:
                self.metadata.update(self.probe())
            except (OSError, subprocess.SubprocessError) as error:
                self.metadata.update(availability="UNAVAILABLE", reason=str(error))
            else:
                self.enabled = True
                self.metadata["availability"] = "CONFIGURED"
        self._write_metadata()

    def _write_metadata(self):
        (self.directory / "collector.json").write_text(json.dumps(self.metadata, indent=2) + "\n")

    def launch_prefix(self) -> tuple[str, ...]:
        if not self.enabled or self.settings.partial_offload:
            return ()
        binary = self.metadata["binary"]
        counters, recording = self.directory / "perf_stat.csv", self.directory / "perf.data"
        return (
            binary, "stat", "-x", ",", "-e", "task-clock,cycles,page-faults,context-switches", "-o", str(counters), "--",
            binary, "record", "-q", "--clockid", "mono", "-e", "cpu-clock", "-F", "99", "-o", str(recording), "--",
        )

    def runtime_ready(self, info):
        if not self.enabled or not self.settings.partial_offload or self.executable != "perf":
            return
        layers = info.get("offloaded_layers")
        if layers and layers[0] >= layers[1]:
            self.enabled = False
            self.metadata.update(availability="UNAVAILABLE", reason="all model layers reside on GPU")
            self._write_metadata()
        else:
            self._attach_pid = info.get("server_pid") or info.get("pid")
            self.metadata["pid"] = self._attach_pid

    def start(self):
        if self._attach_pid is None:
            return
        binary = self.metadata["binary"]
        attach = ("--pid", str(self._attach_pid))
        commands = (
            (binary, "stat", "-x", ",", "-e", "task-clock,cycles,page-faults,context-switches",
             "-o", str(self.directory / "perf_stat.csv"), *attach),
            (binary, "record", "-q", "--clockid", "mono", "-e", "cpu-clock", "-F", "99",
             "-o", str(self.directory / "perf.data"), *attach),
        )
        with (self.directory / "perf_attach.log").open("w") as output:
            try:
                for command in commands:
                    self._processes.append(subprocess.Popen(command, stdout=output, stderr=output,
                                                           stdin=subprocess.DEVNULL))
            except OSError as error:
                self.metadata["reason"] = str(error)

    def observe(self, output):
        pass

    def stop(self):
        for process in self._processes:
            if process.poll() is None:
                with suppress(ProcessLookupError):
                    process.send_signal(signal.SIGINT)
        for process in self._processes:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        return ()

    def validate_artifacts(self):
        if self.enabled:
            success = self.has_native_trace()
            self.metadata["availability"] = "COLLECTED" if success else "UNAVAILABLE"
            if not success:
                self.metadata["reason"] = "The tracer produced no native trace"
            elif self.settings.partial_offload:
                try:
                    with (self.directory / "perf_samples.txt").open("w") as output:
                        subprocess.run(
                            [self.metadata["binary"], "script", "--ns", "-i", str(self.directory / "perf.data"),
                             "-F", "time,comm,pid,tid"], stdout=output, stderr=subprocess.PIPE,
                            check=True, timeout=20,
                        )
                    self.metadata["sample_clock"] = "monotonic"
                except (OSError, subprocess.SubprocessError) as error:
                    self.metadata["sample_export_error"] = str(error)
            self._write_metadata()

    def has_native_trace(self):
        return all(path.is_file() and path.stat().st_size > 0
                   for path in (self.directory / "perf.data", self.directory / "perf_stat.csv"))
