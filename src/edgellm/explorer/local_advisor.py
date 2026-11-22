import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import Field

from edgellm.core.schema import AxisValue, Identifier, ModelSpec, Record
from edgellm.runtimes.llamacpp import LlamaCppRuntime, LlamaLaunchSettings, verify_layer_offload


class AdvisorSettings(Record):
    binary: Path
    revision: str
    model: ModelSpec
    backend: Literal["cpu", "rocm", "vulkan"] = "rocm"
    context_capacity_tokens: int = Field(default=8192, gt=0)
    max_output_tokens: int = Field(default=512, gt=0)
    timeout_s: float = Field(default=180, gt=0)


class SuggestedCandidate(Record):
    candidate_id: Identifier
    rationale: str = Field(min_length=1, max_length=320)


class AdvisorReply(Record):
    proposals: tuple[SuggestedCandidate, ...] = Field(min_length=1, max_length=6)


class ParameterChange(Record):
    parent: Identifier
    changes: dict[str, AxisValue]
    rationale: str = Field(min_length=1, max_length=160)


class ParameterReply(Record):
    proposals: tuple[ParameterChange, ...] = Field(max_length=2)


class LocalAdvisor:
    def __init__(self, settings: AdvisorSettings, base: Path):
        self.model = settings.model.model_copy(update={"path": (base / settings.model.path).resolve()})
        self.runtime = LlamaCppRuntime(LlamaLaunchSettings(
            binary=(base / settings.binary).resolve(), revision=settings.revision,
            backend=settings.backend, context_capacity_tokens=settings.context_capacity_tokens,
            max_output_tokens=settings.max_output_tokens, timeout_s=settings.timeout_s, threads=8, seed=42,
        ))
        self.pid = None
        self._verified_file = None

    @property
    def active(self) -> bool:
        process = self.runtime._process
        return process is not None and process.poll() is None

    def propose(self, render_prompt: Callable[[Callable[[str], int], int], str], log_path: Path, *,
                response_model=AdvisorReply):
        self.pid = None
        stat = self.model.path.stat()
        identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if identity != self._verified_file:
            digest = hashlib.sha256()
            with self.model.path.open("rb") as file:
                for block in iter(lambda: file.read(1024 * 1024), b""):
                    digest.update(block)
            if digest.hexdigest() != self.model.sha256:
                raise ValueError(f"Advisor model SHA-256 mismatch: {self.model.path}")
            self._verified_file = identity
        try:
            device = self.runtime.capabilities()["device"]
            self.runtime.load(self.model, self.runtime.spec, log_path)
            self.pid = self.runtime._process.pid
            verify_layer_offload(log_path.read_text(encoding="utf-8"), device)
            schema = response_model.model_json_schema()
            capacity = min(self.runtime.spec.context_capacity_tokens, self.runtime.chat_context_capacity())
            input_limit = capacity - self.runtime.spec.max_output_tokens - 1
            prompt = render_prompt(lambda text: self.runtime.count_json_prompt_tokens(text, schema), input_limit)
            reply = self.runtime.complete_json(prompt, schema)
            return response_model.model_validate_json(reply)
        finally:
            self.runtime.unload()
