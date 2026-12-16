"""Optional in-process text runtimes. Import native libraries only on the selected host."""
import hashlib
import json
import os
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
        backend = parameters.get("backend")
        quant = parameters.get("quantization")
        if quant not in self.formats.get(backend, ()):
            return f"Unsupported {self.name} backend/precision: {backend}/{quant}"
        expected = dict(runtime=self.name, backend=backend, quantization=quant,
                        decoding="standard")
        for key, value in expected.items():
            if parameters.get(key) != value:
                return f"{self.name} requires {key}={value}"
        for key in ("threads", "max_output_tokens", "context_capacity_tokens"):
            if type(parameters.get(key)) is not int or parameters[key] <= 0:
                return f"Expected positive integer {key}"
        if parameters["max_output_tokens"] >= parameters["context_capacity_tokens"]:
            return "No context left for input"
        # Canonical inactive values keep sparse rows comparable with llama.cpp parents.
        inactive = {"batch_size": 512, "ubatch_size": 256, "gpu_layers": 0,
                    "kv_cache_precision": "f16", "flash_attention": False}
        if parameters.keys() & inactive.keys():
            if any(type(parameters.get(k)) != type(v) or parameters[k] != v for k, v in inactive.items()):
                return "Invalid inactive runtime settings"
            expected.update(inactive)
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
                    files=self.snapshot.files, backend=parameters["backend"], version=version(self.name))

    def load_candidate(self, run, artifacts, *, launcher=()):
        if launcher:
            raise ValueError("External profiler launchers are unsupported for in-process adapters")
        self.params = run.parameters
        info = self.preflight(self.params)
        return {**info, "pid": os.getpid(), **self.load()}

    def check_length(self, count, sample=None):
        target = sample.source.get("target_input_tokens") if sample else None
        if target is not None and int(target) != count:
            raise ValueError(f"Expected {target} prompt tokens, got {count}")
        if not count or count + self.params["max_output_tokens"] > self.params["context_capacity_tokens"]:
            raise ValueError("Empty prompt or context exceeded")

    def unload(self):
        self.model = self.tokenizer = None


class MNNAdapter(LocalText):
    name, formats = "mnn", {"cpu": ("HQQ4",)}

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
    name = "transformers"
    formats = {"rocm": ("BF16",), "cpu": ("BF16", "HQQ8", "HQQ4", "HQQ2")}

    def load(self):
        import torch
        from transformers import AutoTokenizer, Qwen3_5ForConditionalGeneration
        self.device = "cpu" if self.params["backend"] == "cpu" else "cuda:0"
        if self.device != "cpu" and (not torch.version.hip or not torch.cuda.is_available()):
            raise RuntimeError("ROCm device required")
        self.old_threads = torch.get_num_threads()
        torch.set_num_threads(self.params["threads"])
        self.tokenizer = AutoTokenizer.from_pretrained(self.path, local_files_only=True)
        self.model = Qwen3_5ForConditionalGeneration.from_pretrained(
            self.path, local_files_only=True, dtype=torch.bfloat16).eval().to(self.device)
        if self.device == "cpu":
            info = dict(device="cpu", torch=str(torch.__version__))
            quant = self.params["quantization"]
            if quant != "BF16":
                from hqq.core.quantize import BaseQuantizeConfig, HQQLinear
                layers = self.model.model.language_model.layers
                names = [n for n, layer in layers.named_modules() if isinstance(layer, torch.nn.Linear)]
                if not names:
                    raise RuntimeError("No text projections found for HQQ")
                for name in names:
                    config = BaseQuantizeConfig(nbits=int(quant[-1]), group_size=64)
                    layer = HQQLinear(layers.get_submodule(name), config, compute_dtype=torch.bfloat16,
                                      device="cpu")
                    layers.set_submodule(name, layer)
                info.update(hqq=version("hqq"), quantized_text_projections=len(names), group_size=64)
            return info
        if any(p.device != torch.device("cuda:0") for p in self.model.parameters()):
            raise RuntimeError("Incomplete GPU placement")
        return dict(device=torch.cuda.get_device_name(0), hip=torch.version.hip, torch=str(torch.__version__),
                    allocated_bytes=torch.cuda.memory_allocated(0))

    def infer(self, sample, emit):
        import torch
        clock = TokenClock(self.tokenizer, emit)
        batch = self.tokenizer.apply_chat_template(sample.input["messages"], add_generation_prompt=True,
                    enable_thinking=False, return_dict=True, return_tensors="pt").to(self.device)
        length = batch["input_ids"].shape[1]
        self.check_length(length, sample)
        with torch.inference_mode():
            output = self.model.generate(**batch, do_sample=False, max_new_tokens=self.params["max_output_tokens"],
                                         streamer=clock)
        text = self.tokenizer.decode(output[0, length:], skip_special_tokens=True)
        if not text or clock.first is None or output.device != torch.device(self.device):
            raise RuntimeError("Missing generated content or unexpected placement")
        elapsed = clock.last - clock.first
        return InferenceOutput(sample_id=sample.sample_id, text=text, native=dict(
            source="transformers", usage={"completion_tokens": output.shape[1]-length}, ttft_ms=clock.ttft, prompt_len=length, gen_seq_len=output.shape[1]-length,
            decode_tps=(clock.count-1)/elapsed if elapsed > 0 else None, device=str(output.device)))

    def unload(self):
        super().unload()
        if hasattr(self, "old_threads"):
            import torch
            torch.set_num_threads(self.old_threads)
            del self.old_threads


class MLXAdapter(LocalText):
    name = "mlx_lm"
    formats = {"cpu": ("BF16", "Affine8", "Affine4", "Affine2")}

    def load(self):
        import mlx.core as mx
        from mlx_lm import load
        from mlx_lm.utils import quantize_model

        if mx.default_device() != mx.cpu:
            raise RuntimeError("CPU MLX required")
        self.model, self.tokenizer, config = load(str(self.path), return_config=True)
        quant = self.params["quantization"]
        if quant != "BF16":
            self.model, _ = quantize_model(self.model, config, 64, int(quant[-1]))
        mx.eval(self.model.parameters())
        return dict(device=str(mx.default_device()), mlx=version("mlx"),
                    group_size=64 if quant != "BF16" else None)

    def infer(self, sample, emit):
        from mlx_lm import stream_generate

        start = time.perf_counter()
        ids = self.tokenizer.apply_chat_template(sample.input["messages"], tokenize=True,
                                                 add_generation_prompt=True, enable_thinking=False)
        self.check_length(len(ids), sample)
        parts = []
        for step in stream_generate(self.model, self.tokenizer, ids, max_tokens=self.params["max_output_tokens"]):
            if step.text:
                if not parts:
                    ttft = (time.perf_counter() - start) * 1000
                    emit("FIRST_CONTENT_CHUNK", self.name, {"ttft_ms": ttft})
                parts.append(step.text)
        if not parts:
            raise RuntimeError("MLX returned no content")
        return InferenceOutput(sample_id=sample.sample_id, text="".join(parts), native=dict(
            source=self.name, usage={"completion_tokens": step.generation_tokens}, ttft_ms=ttft, prompt_len=len(ids), gen_seq_len=step.generation_tokens,
            decode_tps=step.generation_tps if step.generation_tokens > 1 else None))


class MistralAdapter(LocalText):
    name = "mistralrs"
    formats = {"cpu": ("BF16", "Q8_0", "Q4K", "Q2K")}

    def load(self):
        import mistralrs as rs

        quant = self.params["quantization"]
        isq = None if quant == "BF16" else quant.lower()
        self.model = rs.Runner(rs.Which.MultimodalPlain(model_id=str(self.path), dtype=rs.ModelDType.BF16),
                               max_seqs=1, prefix_cache_n=0, token_source="none", in_situ_quant=isq)
        return dict(model_path=self.model.get_default_model_id(), in_situ_quant=isq)

    def infer(self, sample, emit):
        from mistralrs import ChatCompletionRequest

        request = ChatCompletionRequest(messages=sample.input["messages"], model=str(self.path),
                                        max_tokens=self.params["max_output_tokens"], temperature=0.,
                                        enable_thinking=False, truncate_sequence=False, stream=True)
        start = time.perf_counter()
        parts, usage = [], None
        for chunk in self.model.send_chat_completion_request(request):
            usage = chunk.usage or usage
            for choice in chunk.choices:
                if choice.delta.content:
                    if not parts:
                        ttft = (time.perf_counter() - start) * 1000
                        emit("FIRST_CONTENT_CHUNK", self.name, {"ttft_ms": ttft})
                    parts.append(choice.delta.content)
        if not parts or not usage:
            raise RuntimeError("Incomplete mistral.rs response")
        self.check_length(usage.prompt_tokens, sample)
        return InferenceOutput(sample_id=sample.sample_id, text="".join(parts), native=dict(
            source=self.name, prompt_len=usage.prompt_tokens, gen_seq_len=usage.completion_tokens,
            usage={"completion_tokens": usage.completion_tokens}, ttft_ms=ttft,
            decode_tps=usage.avg_compl_tok_per_sec if usage.total_completion_time_sec > 0 else None))
