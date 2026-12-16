"""Optional in-process text runtimes. Import native libraries only on the selected host."""
import hashlib
import json
import time
from importlib.metadata import version
from pathlib import Path

from pydantic import Field

from edgellm.core.schema import InferenceOutput, Record


class Snapshot(Record):
    directory: Path
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")
    files: dict[str, str] = Field(min_length=1)


class LocalText:
    def __init__(self, settings, base):
        self.snapshot = settings
        self.path = base / settings.directory
        self.model = self.tokenizer = None

    def rejection(self, parameters):
        expected = dict(runtime=self.name, backend=self.backend, quantization=self.quantization,
                        decoding="standard")
        for key, value in expected.items():
            if parameters.get(key) != value:
                return f"{self.name} requires {key}={value}"
        for key in ("threads", "max_output_tokens", "context_capacity_tokens"):
            if type(parameters.get(key)) is not int or parameters[key] <= 0:
                return f"Expected positive integer {key}"
        if parameters["max_output_tokens"] >= parameters["context_capacity_tokens"]:
            return "No context left for input"
        if parameters.keys() - expected.keys() - {"threads", "max_output_tokens", "context_capacity_tokens"}:
            return "Unsupported runtime options"

    def preflight(self, parameters):
        if reason := self.rejection(parameters):
            raise ValueError(reason)
        for name, expected in self.snapshot.files.items():
            path = self.path / name
            with path.open("rb") as stream:
                if len(expected) == 40:
                    # Hugging Face reports Git blob IDs for non-LFS files.
                    digest = hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
                    digest.update(stream.read())
                else:
                    digest = hashlib.file_digest(stream, "sha256")
            if digest.hexdigest() != expected:
                raise ValueError(f"Snapshot mismatch: {path}")
        return dict(adapter=self.name, model_id="Qwen/Qwen3.5-2B", model_revision=self.snapshot.revision,
                    files=self.snapshot.files, backend=self.backend, version=version(self.name))

    def load_candidate(self, run, artifacts, *, launcher=()):
        if launcher:
            raise ValueError("External profiler launchers are unsupported for in-process adapters")
        self.params = run.parameters
        info = self.preflight(self.params)
        return {**info, **self.load()}

    def check_length(self, count):
        if not count or count + self.params["max_output_tokens"] > self.params["context_capacity_tokens"]:
            raise ValueError("Empty prompt or context exceeded")

    def unload(self):
        self.model = self.tokenizer = None


class MNNAdapter(LocalText):
    name, backend, quantization = "mnn", "cpu", "HQQ4"

    def load(self):
        from MNN import llm
        self.model = llm.create(str(self.path / "config.json"))
        config = dict(backend_type="cpu", thread_num=self.params["threads"], use_template=False,
                      jinja={"context": {"enable_thinking": False}}, sampler_type="greedy", reuse_kv=False)
        if not self.model.set_config(json.dumps(config)) or not self.model.load():
            raise RuntimeError("MNN initialization failed")
        return {"settings": config}

    def infer(self, sample, emit):
        self.model.reset()
        prompt = self.model.apply_chat_template(sample.input["messages"])
        self.check_length(len(self.model.tokenizer_encode(prompt)))
        text = self.model.response(prompt, False, self.params["max_output_tokens"])
        ctx = self.model.get_context()
        if ctx["status"] not in (1, 2) or not text:
            raise RuntimeError(f"MNN generation failed, status {ctx['status']}")
        steps = ctx["gen_seq_len"] - 1
        us = ctx["decode_us"]
        native = {k: ctx[k] for k in ("prompt_len", "gen_seq_len", "prefill_us", "decode_us", "status")}
        # The blocking API has no first-content callback. Prefill time is not TTFT.
        native.update(source="mnn", decode_tps=steps * 1e6 / us if us and steps > 0 else None)
        return InferenceOutput(sample_id=sample.sample_id, text=text, native=native)


class TokenClock:
    def __init__(self, tokenizer, emit):
        self.tokenizer, self.emit = tokenizer, emit
        self.prompt = True
        self.first = self.last = None
        self.start = time.perf_counter()

    def put(self, tokens):
        if self.prompt:
            self.prompt = False
            return
        now = time.perf_counter()
        if self.first is None:
            if not self.tokenizer.decode(tokens.flatten().tolist(), skip_special_tokens=True):
                return
            self.first = time.perf_counter()
            self.emit("FIRST_CONTENT_CHUNK", "transformers", {"ttft_ms": self.ttft})
            self.count = 0
        self.count += 1
        self.last = max(now, self.first)

    @property
    def ttft(self):
        return (self.first - self.start) * 1000 if self.first is not None else None

    def end(self):
        pass


class TransformersAdapter(LocalText):
    name, backend, quantization = "transformers", "rocm", "BF16"

    def load(self):
        import torch
        from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
        if not torch.version.hip or not torch.cuda.is_available():
            raise RuntimeError("ROCm device required")
        self.old_threads = torch.get_num_threads()
        torch.set_num_threads(self.params["threads"])
        self.tokenizer = AutoTokenizer.from_pretrained(self.path, local_files_only=True)
        self.model = Qwen3_5ForConditionalGeneration.from_pretrained(
            self.path, local_files_only=True, dtype=torch.bfloat16).eval().to("cuda:0")
        if any(p.device != torch.device("cuda:0") for p in self.model.parameters()):
            raise RuntimeError("Incomplete GPU placement")
        return dict(device=torch.cuda.get_device_name(0), hip=torch.version.hip, torch=str(torch.__version__),
                    allocated_bytes=torch.cuda.memory_allocated(0))

    def infer(self, sample, emit):
        import torch
        clock = TokenClock(self.tokenizer, emit)
        batch = self.tokenizer.apply_chat_template(sample.input["messages"], add_generation_prompt=True,
                    enable_thinking=False, return_dict=True, return_tensors="pt").to("cuda:0")
        length = batch["input_ids"].shape[1]
        self.check_length(length)
        with torch.inference_mode():
            output = self.model.generate(**batch, do_sample=False, max_new_tokens=self.params["max_output_tokens"],
                                         streamer=clock)
        text = self.tokenizer.decode(output[0, length:], skip_special_tokens=True)
        if not text or clock.first is None or not output.is_cuda:
            raise RuntimeError("No content generated on GPU")
        elapsed = clock.last - clock.first
        return InferenceOutput(sample_id=sample.sample_id, text=text, native=dict(
            source="transformers", ttft_ms=clock.ttft, prompt_len=length, gen_seq_len=output.shape[1]-length,
            decode_tps=(clock.count-1)/elapsed if elapsed > 0 else None, device=str(output.device)))

    def unload(self):
        super().unload()
        if hasattr(self, "old_threads"):
            import torch
            torch.set_num_threads(self.old_threads)
            del self.old_threads
