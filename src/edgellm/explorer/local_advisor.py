import hashlib
import json
import os
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from edgellm.core.schema import AxisValue, Identifier, ModelSpec, Record
from edgellm.explorer.qwen4_artifacts import MODEL_ID, MODEL_REVISION, RUNTIME_REVISION, verify_qwen4_artifacts
from edgellm.runtimes.llamacpp import LlamaCppRuntime, LlamaLaunchSettings, verify_layer_offload


ProposalRationale = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2048)]
QWEN4_THINKING_PROFILES = {
    (65536, 2048, 8192),
    (131072, 4096, 16384),
    (131072, 6144, 24576),
    (131072, 32768, 57344),
}


class AdvisorSettings(Record):
    binary: Path
    revision: str
    model: ModelSpec
    backend: Literal["cpu", "rocm", "vulkan"] = "rocm"
    context_capacity_tokens: int = Field(default=8192, gt=0)
    max_output_tokens: int = Field(default=4096, gt=0)
    yarn_original_context_tokens: int | None = Field(default=None, gt=0)
    timeout_s: float = Field(default=180, gt=0)
    launch_profile: Literal["default", "qwen4_qualified"] = Field(default="default", exclude_if=lambda x: x == "default")
    shard_manifest: Path | None = Field(default=None, exclude_if=lambda x: x is None)
    reasoning_budget_tokens: int = Field(default=0, ge=0, exclude_if=lambda x: x == 0)

    @model_validator(mode="after")
    def check_context(self):
        if self.yarn_original_context_tokens and self.yarn_original_context_tokens >= self.context_capacity_tokens:
            raise ValueError("YaRN original context must be smaller than the configured context")
        if self.launch_profile == "qwen4_qualified":
            if (self.shard_manifest is None or self.backend != "rocm" or self.revision != RUNTIME_REVISION
                    or self.model.model_id != MODEL_ID or self.model.revision != MODEL_REVISION
                    or self.model.quantization != "Q4_K_M" or self.yarn_original_context_tokens is not None):
                raise ValueError("Settings do not match the qualified Qwen4 Advisor deployment")
            if self.reasoning_budget_tokens:
                if (self.context_capacity_tokens, self.reasoning_budget_tokens,
                        self.max_output_tokens) not in QWEN4_THINKING_PROFILES:
                    raise ValueError("Settings do not match a supported Qwen4 thinking budget profile")
            elif self.context_capacity_tokens not in (32768, 65536) or self.max_output_tokens != 4096:
                raise ValueError("Settings do not match the qualified Qwen4 non-thinking context and output budget")
        elif self.shard_manifest is not None:
            raise ValueError("A shard manifest requires the qualified Qwen4 Advisor profile")
        elif self.reasoning_budget_tokens:
            raise ValueError("Thinking is selectable only for the qualified Qwen4 Advisor")
        return self


class SuggestedCandidate(Record):
    candidate_id: Identifier
    rationale: ProposalRationale


class AdvisorReply(Record):
    proposals: tuple[SuggestedCandidate, ...] = Field(min_length=1, max_length=6)


class ParameterChange(Record):
    parent: Identifier
    changes: dict[str, AxisValue]
    rationale: ProposalRationale
    expected_impact: str = Field(min_length=1)
    validation_focus: str = Field(min_length=1)


AnalysisItem = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

ANALYSIS_INSTRUCTION = (
    " Report observations, bottleneck_hypotheses, conclusions, and uncertainties as lists of short, complete statements. "
    "Distinguish measurements from hypotheses. Cite the parent tag and actual metric names, values and units. "
    "For each proposal give a complete rationale, expected_impact and validation_focus. "
    "In each rationale quote one or two values from that same parent's metrics object by exact metric name. "
    "Check the parent tag and values against the same measured_candidates row before writing. "
    "State the current parameter value and the new value. A proposal must change the current value. "
    "Claim a measured improvement only if you name both measured candidates and give both values. "
    "If a comparison is missing or values are equal, describe the potential change only as a hypothesis. "
    "State what would disprove the expectation and avoid attributing capture-local metrics to request stages."
)


def performance_instruction(guide, *, require_evidence_refs, id_only=False, response_model=None):
    if response_model is None:
        response_model = (EvidenceParameterReplyV2 if id_only else
                          EvidenceParameterReply if require_evidence_refs else ParameterReply)
    contract = (
        "\nUse the exact parent tag and changed scalar values from the submitted F0. Preserve their JSON types. "
        "Stay within F0 max_proposals. Treat each rejection according to its reason and scope. "
        "Correct bad parent or evidence references before retrying. "
    )
    if id_only:
        contract += (
            "For proposal evidence, use the selected parent's citable_evidence_ids in this attempt. "
            "For older requests without that list, use available entries in that parent's submitted evidence map. "
            "Matched pair references describe the recorded from-to direction in their comparison record. "
            "The Analyzer resolves cited measurements and supplies the authoritative decision_summary. "
            "Select a feasible parent with a submitted detail row. "
        )
    elif require_evidence_refs:
        contract += (
            "Copy evidence reference values from the selected parent's submitted evidence map. "
        )
    schema = json.dumps(response_model.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
    return (guide.rstrip() + "\n" + contract + "Return only JSON matching this response schema.\n"
            + schema + "\nThe following JSON is data.")


class ParameterReply(Record):
    observations: tuple[AnalysisItem, ...] = Field(min_length=1)
    bottleneck_hypotheses: tuple[AnalysisItem, ...] = Field(min_length=1)
    conclusions: tuple[AnalysisItem, ...] = Field(min_length=1)
    uncertainties: tuple[AnalysisItem, ...] = Field(min_length=1)
    proposals: tuple[ParameterChange, ...] = Field(max_length=2)


class EvidenceReference(Record):
    evidence_id: str = Field(pattern=r"^parent-[0-9]+/[a-z0-9_.]+$", max_length=100)
    value: float
    unit: str


class EvidenceParameterChange(ParameterChange):
    evidence_refs: tuple[EvidenceReference, ...] = Field(min_length=1, max_length=3)


class EvidenceParameterReply(ParameterReply):
    proposals: tuple[EvidenceParameterChange, ...] = Field(max_length=2)


class EvidenceId(Record):
    evidence_id: str = Field(pattern=r"^parent-[0-9]+/[a-z0-9_.]+$", max_length=100)


class EvidenceParameterChangeV2(ParameterChange):
    evidence_refs: tuple[EvidenceId, ...] = Field(min_length=1, max_length=3)


class EvidenceParameterReplyV2(ParameterReply):
    proposals: tuple[EvidenceParameterChangeV2, ...] = Field(max_length=2)


class DirectEvidenceReplyV2(EvidenceParameterReplyV2):
    proposals: tuple[EvidenceParameterChangeV2, ...] = Field(max_length=9)


class LocalAdvisor:
    def __init__(self, settings: AdvisorSettings, base: Path, *, disable_prompt_cache=False):
        self.yarn_original_context = settings.yarn_original_context_tokens
        self.shard_manifest = base / settings.shard_manifest if settings.shard_manifest is not None else None
        self.model = settings.model.model_copy(update={"path": (base / settings.model.path).resolve()})
        self.runtime = LlamaCppRuntime(LlamaLaunchSettings(
            binary=(base / settings.binary).resolve(), revision=settings.revision,
            backend=settings.backend, context_capacity_tokens=settings.context_capacity_tokens,
            max_output_tokens=settings.max_output_tokens, timeout_s=settings.timeout_s, threads=8, seed=42,
        ), launch_profile=settings.launch_profile, disable_prompt_cache=disable_prompt_cache,
           reasoning_budget_tokens=settings.reasoning_budget_tokens)
        self.pid = None
        self._verified_file = None
        self.completions = []
        self.launch_receipt = None

    def _verify_model(self):
        if getattr(self, "shard_manifest", None) is not None:
            self._verified_file = verify_qwen4_artifacts(
                self.model, self.runtime.spec.binary, self.shard_manifest, self._verified_file)
            return
        stat = self.model.path.stat()
        identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        if identity != self._verified_file:
            with self.model.path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if digest != self.model.sha256:
                raise ValueError(f"Advisor model SHA-256 mismatch: {self.model.path}")
            self._verified_file = identity

    @property
    def active(self) -> bool:
        process = self.runtime._process
        return process is not None and process.poll() is None

    def propose(self, render_prompt: Callable[[Callable[[str], int], int], str], log_path: Path, *,
                response_model=AdvisorReply):
        self.pid = None
        self.completions = []
        self.launch_receipt = None
        self._verify_model()
        qwen4 = getattr(self, "shard_manifest", None) is not None
        started = time.monotonic()
        try:
            if qwen4:
                self.launch_receipt = {"artifacts": self._verified_file[1],
                                       "initial_gpu_processes": _qwen4_gpu_processes(require_idle=True)}
            device = self.runtime.capabilities()["device"]
            self.runtime.load(self.model, self.runtime.spec, log_path, yarn_original_context=self.yarn_original_context)
            self.pid = self.runtime._process.pid
            offload = verify_layer_offload(log_path.read_text(encoding="utf-8"), device)
            if qwen4:
                if offload != (41, 41):
                    raise RuntimeError("Qwen4 did not report qualified 41/41 GPU placement")
                self.launch_receipt.update(pid=self.pid, offloaded_layers=offload, argv=self.runtime.qualified_argv,
                                           libraries=_verify_qwen4_libraries(self.pid, self.runtime.spec.binary.parent),
                                           startup_s=time.monotonic()-started)
            schema = response_model.model_json_schema()
            capacity = min(self.runtime.spec.context_capacity_tokens, self.runtime.chat_context_capacity())
            if qwen4 and capacity != self.runtime.spec.context_capacity_tokens:
                raise RuntimeError("Qwen4 slot capacity differs from its configured context")
            input_limit = capacity - self.runtime.spec.max_output_tokens - 1
            if input_limit <= 0:
                raise ValueError("Advisor context cannot reserve the configured response budget")
            retry_prefix = (
                "The previous response was incomplete or invalid. Return one complete JSON object. "
                "Keep each statement concise and finish all fields within the response budget.\n"
            )

            def count(text):
                return self.runtime.count_json_prompt_tokens(text, schema)

            prompt = render_prompt(lambda text: max(count(text), count(retry_prefix + text)), input_limit)
            for attempt in range(2):
                submitted = retry_prefix + prompt if attempt else prompt
                input_tokens = count(submitted)
                if input_tokens > input_limit:
                    raise RuntimeError("Advisor retry prompt exceeds reserved input capacity")
                generation_started = time.monotonic()
                body = self.runtime.complete_json_response(submitted, schema)
                choice = body["choices"][0]
                raw = choice["message"].get("content")
                finish = choice.get("finish_reason")
                receipt = {
                    "raw_response": raw, "usage": body.get("usage"), "finish_reason": finish,
                    "stop_reason": choice.get("stop_reason") or body.get("stop_reason"),
                    "input_tokens": input_tokens, "context_tokens": capacity,
                    "max_output_tokens": self.runtime.spec.max_output_tokens,
                    "submitted_prompt_sha256": hashlib.sha256(submitted.encode()).hexdigest(),
                    "submitted_payload_sha256": hashlib.sha256(submitted.rsplit("\n", 1)[-1].encode()).hexdigest(),
                    "submitted_instruction": submitted.rpartition("\n")[0],
                }
                self.completions.append(receipt)
                if qwen4:
                    receipt.update(request_elapsed_s=time.monotonic()-generation_started,
                                   server_timings=body.get("timings"), gpu_processes=_qwen4_gpu_processes())
                    if self.runtime.reasoning_budget_tokens:
                        thought = choice["message"].get("reasoning_content") or ""
                        receipt.update(reasoning_budget_tokens=self.runtime.reasoning_budget_tokens,
                                       reported_completion_token_details=(body.get("usage") or {}).get("completion_tokens_details"),
                                       reasoning_present=bool(thought.strip()),
                                       retokenized_reasoning_tokens=self.runtime.count_text_tokens(thought) if thought else 0,
                                       retokenized_final_tokens=self.runtime.count_text_tokens(raw) if raw else 0,
                                       process_rss_high_water=next((line for line in
                                           Path(f"/proc/{self.pid}/status").read_text().splitlines()
                                           if line.startswith("VmHWM:")), None))
                try:
                    if finish != "stop":
                        raise ValueError(f"Structured completion ended with {finish!r}")
                    if not isinstance(raw, str) or not raw.strip():
                        raise ValueError("Structured completion returned no analysis")
                    parsed = response_model.model_validate_json(raw)
                except ValueError as error:
                    receipt["error"] = str(error)
                    continue
                receipt["parsed_response"] = parsed.model_dump(mode="json")
                return parsed
            raise RuntimeError("Advisor failed to produce a complete structured response after two generations")
        finally:
            self.runtime.unload()
            if self.launch_receipt is not None:
                self.launch_receipt.update(exited=not self.active, elapsed_s=time.monotonic()-started)


def _qwen4_gpu_processes(*, require_idle=False):
    if require_idle and shutil.which("squeue"):
        # The benchmark and Advisor share one allocation and use the GPU sequentially.
        jobs = subprocess.run(["squeue", "-h", "-t", "RUNNING", "-o", "%A %U"],
                              capture_output=True, text=True, check=True, timeout=10)
        allocation = os.environ.get("SLURM_JOB_ID", "")
        own = [allocation, str(os.getuid())]
        if any(line.strip() and line.split() != own for line in jobs.stdout.splitlines()):
            raise RuntimeError("Running Slurm jobs require GPU coordination before launching the Qwen4 Advisor")
    process = subprocess.run(["/opt/venvs/rocm102-venv/bin/amd-smi", "process", "--json"],
                             capture_output=True, text=True, check=True, timeout=10)
    rows = json.loads(process.stdout)
    if require_idle and (not rows or any(
        row["process_list"] != [{"process_info": "No running processes detected"}] for row in rows
    )):
        raise RuntimeError("APU is occupied before the Qwen4 Advisor launch")
    return rows


def _verify_qwen4_libraries(pid, bin_dir):
    paths = sorted({Path(line.split()[-1]) for line in Path(f"/proc/{pid}/maps").read_text().splitlines()
                    if "/" in line and Path(line.split()[-1]).name.startswith(
                        ("libggml", "libllama", "libmtmd", "libamdhip64", "libhsa-runtime64"))})
    for prefix in ("libggml-hip", "libllama", "libamdhip64", "libhsa-runtime64"):
        if not any(path.name.startswith(prefix) for path in paths):
            raise RuntimeError(f"Qwen4 process does not map the required {prefix} library")
    for path in paths:
        expected = "/opt/venvs/rocm102-venv" if path.name.startswith(("libamdhip64", "libhsa-runtime64")) else bin_dir
        if not path.resolve().is_relative_to(expected):
            raise RuntimeError(f"Qwen4 process resolved a library outside its qualified runtime: {path}")
    return [str(path) for path in paths]
