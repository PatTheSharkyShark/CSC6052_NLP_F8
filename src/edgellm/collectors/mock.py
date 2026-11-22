from edgellm.core.schema import TelemetrySample


class MockCollector:
    benchmark_safe = False

    def probe(self) -> dict:
        return {"source": "synthetic"}

    def prepare(self, run, directory):
        self.path = directory / "fixture.trace"

    def start(self):
        self.path.write_text("simulated trace\n", encoding="utf-8")

    def observe(self, output):
        pass

    def stop(self):
        return (TelemetrySample(
            name="power", timestamp_ns=1, clock="synthetic", source="mock",
            value=1, unit="W", domain="synthetic",
        ),)
