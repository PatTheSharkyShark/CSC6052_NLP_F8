import json
import shutil
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path

from edgellm.core.schema import Record


class PerfSettings(Record):
    partial_offload: bool = False
    process_memory: bool = False
    paired_intervals: bool = False


def process_memory_bytes(proc_directory):
    """Read individual process domains without adding overlapping RSS and PSS."""
    metrics = {}
    for filename, fields in (("smaps_rollup", {"Rss": "process_rss", "Pss": "process_pss"}),
                             ("status", {"VmHWM": "process_rss_high_water"})):
        try:
            lines = (proc_directory / filename).read_text().splitlines()
        except OSError:
            continue
        for line in lines:
            key, _, value = line.partition(":")
            parts = value.split()
            if key in fields and len(parts) == 2 and parts[0].isdigit() and parts[1] == "kB":
                metrics[fields[key]] = {"bytes": int(parts[0]) * 1024, "procfs": filename}
    return metrics


class PerfTrace:
    benchmark_safe = False
    optional = True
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
        self._memory_pid = None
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
        pid = info.get("server_pid") or info.get("pid")
        if self.settings.process_memory and self.executable == "perf":
            self._memory_pid = pid
        if not self.enabled or not self.settings.partial_offload or self.executable != "perf":
            return
        layers = info.get("offloaded_layers")
        if layers and layers[0] >= layers[1]:
            self.enabled = False
            self.metadata.update(availability="UNAVAILABLE", reason="all model layers reside on GPU")
            self._write_metadata()
        elif not pid or (self.metadata["backend"] != "cpu" and not layers):
            self.enabled = False
            self.metadata.update(availability="UNAVAILABLE", reason="Effective CPU placement or server PID unavailable")
            self._write_metadata()
        else:
            self._attach_pid = pid
            self.metadata.update(pid=pid, counter_scope="attached_server_process", offloaded_layers=layers)

    def start(self):
        if self._attach_pid is None:
            return
        binary = self.metadata["binary"]
        attach = ("--pid", str(self._attach_pid))
        stat_args = ("-e", "task-clock,cycles,page-faults,context-switches")
        if self.settings.paired_intervals:
            stat_args = ("--no-inherit", "-I", "250", "-e",
                         "{instructions,cycles},task-clock,page-faults,context-switches,cpu-migrations")
            process = Path("/proc") / str(self._attach_pid)
            self.metadata.update(
                perf_interval_ms=250, perf_event_group=["instructions", "cycles"],
                perf_inheritance="disabled, newly created threads may be omitted",
                perf_tids=sorted(int(p.name) for p in (process / "task").iterdir()),
                perf_process_stat=(process / "stat").read_text().strip(),
            )
        commands = (
            (binary, "stat", "-x", ",", *stat_args,
             "-o", str(self.directory / "perf_stat.csv"), *attach),
            (binary, "record", "-q", "--clockid", "mono", "-e", "cpu-clock", "-F", "99",
             "-o", str(self.directory / "perf.data"), *attach),
        )
        with (self.directory / "perf_attach.log").open("w") as output:
            self.metadata["perf_attach_monotonic_ns"] = time.monotonic_ns()
            try:
                for command in commands:
                    self._processes.append(subprocess.Popen(command, stdout=output, stderr=output,
                                                           stdin=subprocess.DEVNULL))
            except OSError as error:
                self.metadata["reason"] = str(error)

    def observe(self, output):
        if not self.settings.process_memory or self.executable != "perf":
            return
        values = process_memory_bytes(Path("/proc") / str(self._memory_pid)) if self._memory_pid else {}
        row = {"pid": self._memory_pid, "request": output.sample_id, "clock": "monotonic",
               "timestamp_ns": time.monotonic_ns(), "scope": "post_request_process_snapshot",
               "metrics": values, "reason": None if values else "Readable process memory fields unavailable"}
        with (self.directory / "process_memory.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(row) + "\n")

    def stop(self):
        if self._processes:
            self.metadata["perf_stop_monotonic_ns"] = time.monotonic_ns()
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
        if self._processes:
            self.metadata["perf_exit_codes"] = [process.returncode for process in self._processes]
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
