import http.client
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Literal

from pydantic import Field

from edgellm.core.schema import InferenceOutput, ModelSpec, Record, RunSpec, TaskSample
from edgellm.runtimes.base import EventSink


class LlamaLaunchSettings(Record):
    binary: Path
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    backend: Literal["cpu", "rocm", "vulkan"]
    context_capacity_tokens: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    seed: int = Field(ge=0)
    timeout_s: float = Field(gt=0)
    threads: int | None = Field(default=None, gt=0)
    batch_size: int | None = Field(default=None, gt=0)
    ubatch_size: int | None = Field(default=None, gt=0)
    flash_attention: bool | None = None


def verify_layer_offload(log: str, device: str) -> tuple[int, int] | None:
    counts = [(int(done), int(total)) for done, total in re.findall(r"offloaded (\d+)/(\d+) layers to GPU", log)]
    if device == "cpu":
        if any(done for done, _ in counts):
            raise RuntimeError("CPU run unexpectedly offloaded model layers to GPU")
    elif not counts or any(done != total or total == 0 for done, total in counts):
        raise RuntimeError(f"llama-server did not report full model-layer offload on {device}")
    elif not re.search(rf"\busing device {re.escape(device)}\b", log):
        raise RuntimeError(f"llama-server did not report model placement on {device}")
    return counts[-1] if counts else None


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: Path, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.socket_path))


class LlamaCppRuntime:
    def __init__(self, spec: LlamaLaunchSettings):
        self.spec = spec
        self._process = None
        self._socket_dir = None
        self._device = None
        self._wrapped = False

    def _inspect(self, option: str) -> str:
        result = subprocess.run(
            [str(self.spec.binary), option], capture_output=True, text=True, timeout=10,
        )
        output = (result.stdout + result.stderr).strip()
        if result.returncode:
            raise RuntimeError(f"llama-server {option} exited {result.returncode}: {output}")
        return output

    def capabilities(self) -> dict:
        version = self._inspect("--version")
        if not re.search(rf"\b{self.spec.revision[:7]}[0-9a-f]*\b", version):
            raise ValueError(f"llama-server does not report expected revision {self.spec.revision[:7]}: {version}")
        devices = self._inspect("--list-devices")
        rocm_devices = re.findall(r"^\s*(ROCm\d+):", devices, flags=re.MULTILINE)
        vulkan_devices = re.findall(r"^\s*(Vulkan\d+):", devices, flags=re.MULTILINE)
        matching = {"cpu": ["cpu"], "rocm": rocm_devices, "vulkan": vulkan_devices}[self.spec.backend]
        if not matching:
            raise ValueError(f"The pinned llama-server build reports no {self.spec.backend} devices")
        self._device = matching[0]
        return {
            "adapter": "llama_cpp", "binary": str(self.spec.binary),
            "revision": self.spec.revision, "version": version,
            "backend": self.spec.backend, "rocm_devices": rocm_devices,
            "device": self._device, "vulkan_devices": vulkan_devices,
        }

    def load(self, model: ModelSpec, config: LlamaLaunchSettings, log_path: Path, *, launcher: tuple[str, ...] = ()) -> None:
        self._socket_dir = tempfile.TemporaryDirectory(prefix="edgellm-", dir="/tmp")
        self._socket_path = Path(self._socket_dir.name) / "llama.sock"
        backend = ["--device", "none", "--gpu-layers", "0"]
        if config.backend != "cpu":
            if self._device is None:
                raise RuntimeError("GPU device discovery must succeed before loading the model")
            backend = ["--device", self._device, "--gpu-layers", "all"]
        command = [
            str(config.binary), "--model", str(model.path), "--host", str(self._socket_path),
            "--ctx-size", str(config.context_capacity_tokens), "--parallel", "1",
            "--no-warmup", "--reasoning", "off", "--log-verbosity", "4", *backend,
        ]
        for option, value in (
            ("--threads", config.threads), ("--batch-size", config.batch_size),
            ("--ubatch-size", config.ubatch_size),
            ("--flash-attn", {True: "on", False: "off"}.get(config.flash_attention)),
        ):
            if value is not None:
                command.extend([option, str(value)])
        with log_path.open("x", encoding="utf-8") as log:
            self._wrapped = bool(launcher)
            self._process = subprocess.Popen(
                [*launcher, *command], stdout=log, stderr=subprocess.STDOUT, start_new_session=self._wrapped,
            )
        deadline = time.monotonic() + config.timeout_s
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(f"llama-server exited during startup. See {log_path}")
            try:
                status, _ = self._request("GET", "/health", timeout=1)
                if status == 200:
                    return
            except OSError:
                pass
            time.sleep(0.1)
        raise TimeoutError(f"llama-server startup timed out. See {log_path}")

    def _request(self, method: str, path: str, body=None, *, timeout: float):
        connection = UnixHTTPConnection(self._socket_path, timeout)
        try:
            payload = json.dumps(body) if body is not None else None
            connection.request(method, path, payload, {"Content-Type": "application/json"})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def complete_json(self, prompt: str, schema: dict) -> str:
        status, body = self._request("POST", "/v1/chat/completions", {
            "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "seed": self.spec.seed, "max_tokens": self.spec.max_output_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"schema": schema}},
        }, timeout=self.spec.timeout_s)
        if status != 200:
            raise RuntimeError(f"Structured completion failed with HTTP {status}: {body}")
        return body["choices"][0]["message"]["content"]

    def unload(self) -> None:
        try:
            if self._process is not None and self._process.poll() is None:
                if self._wrapped:
                    os.killpg(self._process.pid, signal.SIGINT)
                else:
                    self._process.terminate()
                try:
                    self._process.wait(timeout=20 if self._wrapped else 5)
                except subprocess.TimeoutExpired:
                    if self._wrapped:
                        os.killpg(self._process.pid, signal.SIGKILL)
                    else:
                        self._process.kill()
                    self._process.wait()
        finally:
            if self._socket_dir is not None:
                self._socket_dir.cleanup()
            self._process = self._socket_dir = None

    def stream(self, sample: TaskSample, emit: EventSink) -> InferenceOutput:
        body = {
            "messages": sample.input["messages"], "max_tokens": self.spec.max_output_tokens,
            "seed": self.spec.seed, "temperature": 0, "cache_prompt": False, "stream": True,
            "stream_options": {"include_usage": True},
        }
        connection = UnixHTTPConnection(self._socket_path, self.spec.timeout_s)
        content = []
        timings, usage, finish, ttft = None, None, None, None
        try:
            start = time.monotonic_ns()
            connection.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise RuntimeError(f"Generation HTTP {response.status}: {response.read(2048).decode(errors='replace')}")
            for line in response:
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                chunk = json.loads(data)
                if "error" in chunk:
                    raise RuntimeError(f"Streaming generation failed: {chunk['error']}")
                if chunk.get("timings") is not None:
                    timings = chunk["timings"]
                if chunk.get("usage") is not None:
                    usage = chunk["usage"]
                for choice in chunk.get("choices", ()):
                    text = choice.get("delta", {}).get("content")
                    if isinstance(text, str) and text:
                        if ttft is None:
                            ttft = (time.monotonic_ns() - start) / 1_000_000
                            emit("FIRST_CONTENT_CHUNK", "llama_cpp_client", {"ttft_ms": ttft})
                        content.append(text)
                    finish = choice.get("finish_reason") or finish
        finally:
            connection.close()
        if not content or finish is None or not isinstance(timings, dict):
            raise RuntimeError("Incomplete llama-server stream (text, finish reason, or native timings missing)")
        target = sample.source.get("target_input_tokens")
        if target is not None and (usage or {}).get("prompt_tokens") != int(target):
            raise ValueError(f"Observed prompt tokens {(usage or {}).get('prompt_tokens')} differ from target {target}")
        emit("NATIVE_TIMING", "llama_cpp", timings)
        return InferenceOutput(sample_id=sample.sample_id, text="".join(content), native={
            "source": "llama_cpp", "ttft_ms": ttft, "decode_tps": timings.get("predicted_per_second"),
            "timings": timings, "usage": usage, "finish_reason": finish,
        })


class LlamaSettings(Record):
    binary: Path
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    models: dict[str, ModelSpec]
    seed: int = Field(default=42, ge=0)
    timeout_s: float = Field(default=120, gt=0)
    probe_matrix: bool = False
    benchmark_binary: Path | None = None
    benchmark_input_tokens: int = Field(default=512, gt=0)


class LlamaCppAdapter:
    def __init__(self, settings: LlamaSettings, base: Path):
        self.settings = settings
        self.base = base
        self._runtime = None
        self._verified = {}
        self._backend_rejections = {}

    def rejection(self, parameters: dict) -> str | None:
        allowed = {
            "runtime", "backend", "quantization", "context_capacity_tokens", "max_output_tokens", "decoding",
            "threads", "batch_size", "ubatch_size", "flash_attention",
        }
        if extra := parameters.keys() - allowed:
            return f"Unsupported llama.cpp parameters: {', '.join(sorted(extra))}"
        if parameters.get("backend") not in {"cpu", "rocm", "vulkan"}:
            return "llama.cpp supports CPU, ROCm, and Vulkan in this adapter"
        if parameters.get("quantization") not in self.settings.models:
            return "The requested quantization has no configured artifact"
        if parameters.get("decoding", "standard") != "standard":
            return "This adapter declares standard decoding only"
        for name in ("context_capacity_tokens", "max_output_tokens", "threads", "batch_size", "ubatch_size"):
            if name in parameters and (type(parameters[name]) is not int or parameters[name] < 1):
                return f"{name} must be a positive integer"
        if parameters.get("max_output_tokens", 64) >= parameters.get("context_capacity_tokens", 2048):
            return "The context capacity must exceed the output token cap"
        if parameters.get("ubatch_size", 1) > parameters.get("batch_size", 2048):
            return "ubatch_size cannot exceed batch_size"
        if "flash_attention" in parameters and type(parameters["flash_attention"]) is not bool:
            return "flash_attention must be a boolean"
        if self.settings.probe_matrix:
            model, launch = self._inputs(parameters)
            if not model.path.is_file():
                return f"Configured GGUF is unavailable: {model.path}"
            if launch.backend not in self._backend_rejections:
                try:
                    LlamaCppRuntime(launch).capabilities()
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                    self._backend_rejections[launch.backend] = str(error)
                else:
                    self._backend_rejections[launch.backend] = None
            return self._backend_rejections[launch.backend]
        return None

    def _digest(self, path: Path) -> str:
        stat = path.stat()
        identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        cached = self._verified.get(path)
        if cached is not None and cached[0] == identity:
            return cached[1]
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        result = digest.hexdigest()
        self._verified[path] = (identity, result)
        return result

    def _verify_model(self, model: ModelSpec) -> None:
        with model.path.open("rb") as stream:
            if stream.read(4) != b"GGUF":
                raise ValueError(f"Expected GGUF: {model.path}")
        if self._digest(model.path) != model.sha256:
            raise ValueError(f"Model SHA-256 mismatch: {model.path}")

    def _build_metadata(self, binary: Path) -> dict:
        metadata = {"server_sha256": self._digest(binary)}
        for backend in ("hip", "vulkan"):
            library = binary.with_name(f"libggml-{backend}.so")
            if library.is_file():
                metadata[f"{backend}_library_sha256"] = self._digest(library)
        cache = binary.parent.parent / "CMakeCache.txt"
        if cache.is_file():
            keys = {"CMAKE_BUILD_TYPE", "CMAKE_HIP_COMPILER", "CMAKE_HIP_FLAGS_RELEASE", "AMDGPU_TARGETS"}
            settings = {}
            for line in cache.read_text(encoding="utf-8").splitlines():
                name, _, _ = line.partition(":")
                if name in keys and "=" in line:
                    settings[name] = line.split("=", 1)[1]
            metadata["cmake"] = settings
        return metadata

    def _inputs(self, parameters: dict) -> tuple[ModelSpec, LlamaLaunchSettings]:
        model = self.settings.models[parameters["quantization"]]
        model = model.model_copy(update={"path": (self.base / model.path).resolve()})
        if model.quantization != parameters["quantization"]:
            raise ValueError(f"Quantization does not match the configured artifact: {model.path}")
        spec = LlamaLaunchSettings(
            binary=(self.base / self.settings.binary).resolve(), revision=self.settings.revision,
            backend=parameters["backend"], context_capacity_tokens=parameters.get("context_capacity_tokens", 2048),
            max_output_tokens=parameters.get("max_output_tokens", 64), threads=parameters.get("threads"),
            batch_size=parameters.get("batch_size"), ubatch_size=parameters.get("ubatch_size"),
            flash_attention=parameters.get("flash_attention"),
            seed=self.settings.seed, timeout_s=self.settings.timeout_s,
        )
        return model, spec

    def preflight(self, parameters: dict) -> dict:
        model, spec = self._inputs(parameters)
        self._verify_model(model)
        return {
            **LlamaCppRuntime(spec).capabilities(), "build": self._build_metadata(spec.binary),
            "model_artifact": model.model_dump(mode="json"),
        }

    def _benchmark(self, model: ModelSpec, spec: LlamaLaunchSettings, warmups: int, device: str, artifacts: Path) -> None:
        binary = (self.base / self.settings.benchmark_binary).resolve()
        command = [
            str(binary), "-m", str(model.path), "-dev", "none" if device == "cpu" else device,
            "-ngl", "0" if device == "cpu" else "999", "-p", str(self.settings.benchmark_input_tokens),
            "-n", str(spec.max_output_tokens), "-r", str(warmups + 1), "--no-warmup", "-o", "jsonl",
        ]
        for option, value in (
            ("-t", spec.threads), ("-b", spec.batch_size), ("-ub", spec.ubatch_size),
            ("-fa", {True: "on", False: "off"}.get(spec.flash_attention)),
        ):
            if value is not None:
                command.extend([option, str(value)])
        with ((artifacts / "llama-bench.jsonl").open("x") as output,
              (artifacts / "llama-bench.log").open("x") as log):
            subprocess.run(command, stdout=output, stderr=log, timeout=spec.timeout_s, check=True)

    def load_candidate(self, run: RunSpec, artifacts: Path, *, launcher: tuple[str, ...] = ()) -> dict:
        model, spec = self._inputs(run.parameters)
        self._verify_model(model)
        self._runtime = LlamaCppRuntime(spec)
        capabilities = self._runtime.capabilities()
        build = self._build_metadata(spec.binary)
        if self.settings.benchmark_binary is not None and run.profile in {"benchmark", "confirmation_benchmark"}:
            self._benchmark(model, spec, run.warmups, capabilities["device"], artifacts)
        log = artifacts / "llama-server.log"
        self._runtime.load(model, spec, log, launcher=launcher)
        offload = verify_layer_offload(log.read_text(encoding="utf-8"), capabilities["device"])
        return {
            **capabilities, "pid": self._runtime._process.pid, "build": build,
            "model_id": model.model_id, "model_revision": model.revision,
            "offloaded_layers": list(offload) if offload else None,
            "model_artifact": model.model_dump(mode="json"), "protocol": "single_stream_chat_no_prompt_cache_v1",
            "generation": {"seed": spec.seed, "context_capacity_tokens": spec.context_capacity_tokens,
                           "max_output_tokens": spec.max_output_tokens, "threads": spec.threads},
        }

    def infer(self, sample, emit):
        return self._runtime.stream(sample, emit)

    def unload(self):
        if self._runtime is not None:
            try:
                self._runtime.unload()
            finally:
                self._runtime = None
