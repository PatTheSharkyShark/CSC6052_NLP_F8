from edgellm.core.schema import InferenceOutput


class MockRuntime:
    def unload(self) -> None:
        self._parameters = {}

    def rejection(self, parameters: dict) -> str | None:
        return None

    def preflight(self, parameters: dict) -> dict:
        return {"adapter": "mock", "simulated": True}

    def load_candidate(self, run, artifacts) -> dict:
        self._parameters = run.parameters
        return {"adapter": "mock", "protocol": "synthetic_v1", "model_id": "mock", "model_revision": "1", "simulated": True}

    def infer(self, sample, emit) -> InferenceOutput:
        rate = 40 if self._parameters.get("backend") == "rocm" else 20
        if self._parameters.get("quantization") == "Q4_K_M":
            rate += 5
        return InferenceOutput(sample_id=sample.sample_id, text="A", native={
            "source": "synthetic", "decode_tps": rate, "ttft_ms": 500 / rate,
        })
