from edgellm.collectors.perf import PerfTrace


class RocprofTrace(PerfTrace):
    executable = "rocprofv3"
    backend = "rocm"

    def applies(self, parameters):
        return parameters.get("backend") == self.backend

    def launch_prefix(self) -> tuple[str, ...]:
        if not self.enabled:
            return ()
        return (
            self.metadata["binary"], "--hip-runtime-trace", "--kernel-trace", "--memory-copy-trace",
            "--output-format", "rocpd", "csv", "--output-directory", str(self.directory), "--",
        )

    def has_native_trace(self):
        return any(path.stat().st_size > 0 for path in self.directory.rglob("*.db"))
