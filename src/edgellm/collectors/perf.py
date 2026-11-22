import json
import shutil
import subprocess


class PerfTrace:
    benchmark_safe = False
    executable = "perf"
    backend = "cpu"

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
        if self.metadata["backend"] != self.backend:
            self.metadata.update(availability="UNAVAILABLE", reason=f"{self.executable} is configured for {self.backend}")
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
        if not self.enabled:
            return ()
        binary = self.metadata["binary"]
        counters, recording = self.directory / "perf_stat.csv", self.directory / "perf.data"
        return (
            binary, "stat", "-x", ",", "-e", "task-clock,cycles,page-faults,context-switches", "-o", str(counters), "--",
            binary, "record", "-q", "-e", "cpu-clock", "-F", "99", "-o", str(recording), "--",
        )

    def start(self):
        pass

    def observe(self, output):
        pass

    def stop(self):
        return ()

    def validate_artifacts(self):
        if self.enabled:
            success = self.has_native_trace()
            self.metadata["availability"] = "COLLECTED" if success else "UNAVAILABLE"
            if not success:
                self.metadata["reason"] = "The tracer produced no native trace"
            self._write_metadata()

    def has_native_trace(self):
        path = self.directory / "perf.data"
        return path.is_file() and path.stat().st_size > 0
