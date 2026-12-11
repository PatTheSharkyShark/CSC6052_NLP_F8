import http.client
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path
from typing import Literal

from pydantic import Field

from edgellm.core.schema import InferenceOutput, ModelSpec, Record, RunSpec, TaskSample
from edgellm.runtimes.base import EventSink


class LlamaLaunchSettings(Record):
    binary: Path
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    backend: Literal["cpu", "rocm", "vulkan", "cuda"]
    device: str | None = None
    environment: dict[str, str] = Field(default_factory=dict)
    context_capacity_tokens: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    seed: int = Field(ge=0)
    timeout_s: float = Field(gt=0)
    threads: int | None = Field(default=None, gt=0)
    batch_size: int | None = Field(default=None, gt=0)
    ubatch_size: int | None = Field(default=None, gt=0)
    flash_attention: bool | None = None
    decoding: Literal["standard", "ngram_simple", "draft_simple"] = "standard"
    gpu_layers: int | Literal["all"] = "all"
    kv_cache_precision: Literal["f16", "q8_0", "q4_0"] = "f16"
    draft_path: Path | None = None
    ngram_lookup_tokens: int = Field(default=3, ge=1, le=1024)
    ngram_draft_tokens: int = Field(default=4, ge=1, le=1024)
    diagnostic_metrics: bool = False
    diagnostic_debug: bool = False


def verify_layer_offload(log: str, device: str, expected: int | Literal["all"] = "all", *, draft=False) -> tuple[int, int] | None:
    counts = [(int(done), int(total)) for done, total in re.findall(r"offloaded (\d+)/(\d+) layers to GPU", log)]
    if device == "cpu":
        if any(done for done, _ in counts):
            raise RuntimeError("CPU run unexpectedly offloaded model layers to GPU")
    else:
        if not counts or len(counts) < (2 if draft else 1):
            raise RuntimeError(f"llama-server did not report model-layer offload on {device}")
        done, total = counts[0]
        if not total or done != (total if expected == "all" else min(expected, total)):
            requested = "full" if expected == "all" else f"{expected}-layer"
            raise RuntimeError(f"llama-server did not report {requested} target GPU offload on {device}: {done}/{total}")
        if draft and (counts[-1][0] != counts[-1][1] or not counts[-1][1]):
            raise RuntimeError(f"Unexpected draft GPU offload on {device}")
        if not re.search(rf"\busing device {re.escape(device)}\b", log):
            raise RuntimeError(f"llama-server did not report model placement on {device}")
    return counts[0] if counts else None


class UnixHTTPConnection(http.client.HTTPConnection):
    def __init__(self, socket_path: Path, timeout: float):
        super().__init__("localhost", timeout=timeout)
        self.socket_path = socket_path

    def connect(self) -> None:
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.socket_path))


class LlamaCppRuntime:
    def __init__(self, spec: LlamaLaunchSettings, *, launch_profile="default", disable_prompt_cache=False,
                 reasoning_budget_tokens=0):
        self.spec = spec
        self.launch_profile = launch_profile
        self.reasoning_budget_tokens = reasoning_budget_tokens
        self.disable_prompt_cache = disable_prompt_cache or launch_profile == "qwen4_qualified"
        self._process = None
        self._socket_dir = None
        self._device = None
        self._wrapped = False

    def _qwen4_environment(self):
        env = os.environ.copy()
        env.pop("LD_LIBRARY_PATH", None)
        env["GGML_CUDA_DISABLE_GRAPHS"] = "1"
        return env

    def _inspect(self, option: str) -> str:
        env = self._qwen4_environment() if self.launch_profile == "qwen4_qualified" else (
            {**os.environ, **self.spec.environment} if self.spec.environment else None
        )
        result = subprocess.run(
            [str(self.spec.binary), option], capture_output=True, text=True, timeout=10,
            **({"env": env} if env is not None else {}),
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
        cuda_devices = re.findall(r"^\s*(CUDA\d+):", devices, flags=re.MULTILINE)
        matching = {"cpu": ["cpu"], "rocm": rocm_devices, "vulkan": vulkan_devices,
                    "cuda": cuda_devices}[self.spec.backend]
        if self.spec.device is not None:
            matching = [device for device in matching if device == self.spec.device]
        if not matching:
            requested = f" matching {self.spec.device}" if self.spec.device else ""
            raise ValueError(f"The pinned llama-server build reports no {self.spec.backend} devices{requested}")
        self._device = matching[0]
        return {
            "adapter": "llama_cpp", "binary": str(self.spec.binary),
            "revision": self.spec.revision, "version": version,
            "backend": self.spec.backend, "rocm_devices": rocm_devices,
            "device": self._device, "vulkan_devices": vulkan_devices,
            **({"cuda_devices": cuda_devices} if self.spec.backend == "cuda" else {}),
        }

    def load(self, model: ModelSpec, config: LlamaLaunchSettings, log_path: Path, *,
             launcher: tuple[str, ...] = (), yarn_original_context: int | None = None) -> None:
        self._socket_dir = tempfile.TemporaryDirectory(prefix="edgellm-", dir="/tmp")
        self._socket_path = Path(self._socket_dir.name) / "llama.sock"
        backend = ["--device", "none", "--gpu-layers", "0"]
        if config.backend != "cpu":
            if self._device is None:
                raise RuntimeError("GPU device discovery must succeed before loading the model")
            backend = ["--device", self._device, "--gpu-layers", str(config.gpu_layers)]
        command = [
            str(config.binary), "--model", str(model.path), "--host", str(self._socket_path),
            "--ctx-size", str(config.context_capacity_tokens), "--parallel", "1",
            "--no-warmup", "--reasoning", "off", "--log-verbosity", "4", *backend,
        ]
        if yarn_original_context is not None:
            command.extend(("--rope-scaling", "yarn", "--rope-scale",
                            str(config.context_capacity_tokens / yarn_original_context),
                            "--yarn-orig-ctx", str(yarn_original_context)))
        env = {**os.environ, **config.environment} if config.environment else None
        self._metric_counters = {}
        if config.diagnostic_metrics:
            command.extend(("--metrics", "--log-timestamps"))
        if config.diagnostic_debug:
            command.extend(("--log-verbosity", "5"))
            env = {**(env if env is not None else os.environ), "LLAMA_TRACE": "1"}
        if config.decoding == "ngram_simple":
            command.extend(("--spec-type", "ngram-simple",
                            "--spec-ngram-simple-size-n", str(config.ngram_lookup_tokens),
                            "--spec-ngram-simple-size-m", str(config.ngram_draft_tokens)))
        elif config.decoding == "draft_simple":
            command.extend(("--spec-type", "draft-simple", "--spec-draft-model", str(config.draft_path),
                            "--spec-draft-n-max", str(config.ngram_draft_tokens),
                            "--spec-draft-device", self._device or "none",
                            "--spec-draft-ngl", "0" if config.backend == "cpu" else "all"))
        if config.kv_cache_precision != "f16":
            command.extend(("--cache-type-k", config.kv_cache_precision, "--cache-type-v", config.kv_cache_precision))
        for option, value in (
            ("--threads", config.threads), ("--batch-size", config.batch_size),
            ("--ubatch-size", config.ubatch_size),
            ("--flash-attn", {True: "on", False: "off"}.get(config.flash_attention)),
        ):
            if value is not None:
                command.extend([option, str(value)])
        if self.launch_profile == "qwen4_qualified":
            if config.backend != "rocm" or launcher or yarn_original_context is not None:
                raise ValueError("Qwen4 qualified Advisor requires native ROCm, no launcher and no YaRN override")
            command = [
                str(config.binary), "--host", str(self._socket_path), "--alias", "qwen4-35b-a3b",
                "-m", str(model.path), "-ngl", "99", "-np", "1", "-c", str(config.context_capacity_tokens),
                "-b", "2048", "-ub", "512", "--no-cache-prompt", "--reasoning-budget", str(self.reasoning_budget_tokens),
                "--no-mmproj", "--fit", "off", "--spec-type", "none", "--log-verbose",
            ]
            if self.reasoning_budget_tokens:
                command.extend(("--reasoning", "on", "--reasoning-format", "deepseek"))
            env = self._qwen4_environment()
            self.qualified_argv = command
        with log_path.open("x", encoding="utf-8") as log:
            self._wrapped = bool(launcher)
            self._process = subprocess.Popen(
                [*launcher, *command], stdout=log, stderr=subprocess.STDOUT, start_new_session=self._wrapped, env=env,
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

    def _request(self, method: str, path: str, body=None, *, timeout: float, raw=False):
        connection = UnixHTTPConnection(self._socket_path, timeout)
        try:
            payload = json.dumps(body) if body is not None else None
            connection.request(method, path, payload, {"Content-Type": "application/json"})
            response = connection.getresponse()
            content = response.read()
            return response.status, content if raw else json.loads(content)
        finally:
            connection.close()

    def _json_completion_body(self, prompt: str, schema: dict) -> dict:
        return {
            "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "seed": self.spec.seed, "max_tokens": self.spec.max_output_tokens,
            "response_format": {"type": "json_schema", "json_schema": {"schema": schema}},
            **({"model": "qwen4-35b-a3b"} if self.launch_profile == "qwen4_qualified" else {}),
            **({"cache_prompt": False} if self.disable_prompt_cache else {}),
        }

    def chat_context_capacity(self) -> int:
        status, body = self._request("GET", "/props", timeout=self.spec.timeout_s)
        if status != 200:
            raise RuntimeError(f"Cannot read llama-server context capacity: HTTP {status}: {body}")
        return body["default_generation_settings"]["n_ctx"]

    def count_text_tokens(self, content: str) -> int | None:
        status, body = self._request("POST", "/tokenize", {"content": content, "add_special": False},
                                     timeout=self.spec.timeout_s)
        return len(body["tokens"]) if status == 200 else None

    def count_json_prompt_tokens(self, prompt: str, schema: dict) -> int:
        status, body = self._request(
            "POST", "/v1/chat/completions/input_tokens", self._json_completion_body(prompt, schema),
            timeout=self.spec.timeout_s,
        )
        if status != 200:
            raise RuntimeError(f"Cannot count Advisor prompt tokens: HTTP {status}: {body}")
        return body["input_tokens"]

    def complete_json(self, prompt: str, schema: dict) -> str:
        return self.complete_json_response(prompt, schema)["choices"][0]["message"]["content"]

    def complete_json_response(self, prompt: str, schema: dict) -> dict:
        status, body = self._request(
            "POST", "/v1/chat/completions", self._json_completion_body(prompt, schema),
            timeout=self.spec.timeout_s,
        )
        if status != 200:
            raise RuntimeError(f"Structured completion failed with HTTP {status}: {body}")
        return body

    def diagnostic_counters(self):
        try:
            status, body = self._request("GET", "/metrics", timeout=2, raw=True)
            if status != 200:
                return {"status": "UNAVAILABLE", "reason": f"HTTP {status}"}
            counters = {}
            for line in body.decode().splitlines():
                if not line.startswith(("llamacpp:n_decode_total ", "llamacpp:spec_decode_num_")):
                    continue
                name, value = line.split()
                counters[name.removeprefix("llamacpp:")] = int(float(value))
            if "n_decode_total" not in counters:
                return {"status": "UNAVAILABLE", "reason": "Native decode counter missing"}
            previous = self._metric_counters
            self._metric_counters = counters
            return {"status": "COLLECTED", "total": counters,
                    "request_delta": {name: count - previous.get(name, 0) for name, count in counters.items()}}
        except (OSError, ValueError, http.client.HTTPException) as error:
            self._metric_counters = {}
            return {"status": "UNAVAILABLE", "reason": str(error)}

    def unload(self) -> None:
        try:
            if self._process is not None and self._process.poll() is None:
                if self._wrapped:
                    target = self._profiled_server_pid()
                    if target is not None:
                        with suppress(ProcessLookupError):
                            os.kill(target, signal.SIGINT)
                    else:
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

    def _profiled_server_pid(self):
        # Signal the inference process first so profiler parents can flush and
        # wait for their child normally, especially when perf wraps rocprofv3.
        binary = self.spec.binary.resolve()
        remaining = [self._process.pid]
        while remaining:
            pid = remaining.pop()
            process = Path("/proc") / str(pid)
            try:
                if (process / "exe").resolve(strict=True) == binary:
                    return pid
                children = (process / "task" / str(pid) / "children").read_text()
                remaining.extend(int(child) for child in children.split())
            except (OSError, ValueError):
                continue
        return None

    def stream(self, sample: TaskSample, emit: EventSink) -> InferenceOutput:
        body = {
            "messages": sample.input["messages"], "max_tokens": self.spec.max_output_tokens,
            "seed": self.spec.seed, "temperature": 0, "cache_prompt": False, "stream": True,
            "stream_options": {"include_usage": True},
        }
        connection = UnixHTTPConnection(self._socket_path, self.spec.timeout_s)
        content = []
        timings, usage, finish, ttft = None, None, None, None
        timed_out = threading.Event()
        watchdog = None
        try:
            start = time.monotonic_ns()
            connection.connect()
            stream_socket = connection.sock

            def interrupt_stream():
                timed_out.set()
                with suppress(OSError):
                    stream_socket.shutdown(socket.SHUT_RDWR)

            remaining = self.spec.timeout_s - (time.monotonic_ns() - start) / 1_000_000_000
            watchdog = threading.Timer(max(0, remaining), interrupt_stream)
            watchdog.start()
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
        except (OSError, http.client.HTTPException) as error:
            if timed_out.is_set() or isinstance(error, TimeoutError):
                raise TimeoutError(f"Generation exceeded {self.spec.timeout_s:g} s for {sample.sample_id}") from error
            raise
        finally:
            if watchdog is not None:
                watchdog.cancel()
                watchdog.join()
            connection.close()
        if timed_out.is_set():
            raise TimeoutError(f"Generation exceeded {self.spec.timeout_s:g} s for {sample.sample_id}")
        if not content or finish is None or not isinstance(timings, dict):
            raise RuntimeError("Incomplete llama-server stream (text, finish reason, or native timings missing)")
        target = sample.source.get("target_input_tokens")
        if target is not None and (usage or {}).get("prompt_tokens") != int(target):
            raise ValueError(f"Observed prompt tokens {(usage or {}).get('prompt_tokens')} differ from target {target}")
        emit("NATIVE_TIMING", "llama_cpp", timings)
        native = {
            "source": "llama_cpp", "ttft_ms": ttft, "decode_tps": timings.get("predicted_per_second"),
            "timings": timings, "usage": usage, "finish_reason": finish,
        }
        if self.spec.diagnostic_metrics:
            native["server_counters"] = self.diagnostic_counters()
        return InferenceOutput(sample_id=sample.sample_id, text="".join(content), native=native)


class LlamaSettings(Record):
    binary: Path
    revision: str = Field(pattern=r"^[0-9a-f]{40}$")
    models: dict[str, ModelSpec]
    seed: int = Field(default=42, ge=0)
    timeout_s: float = Field(default=120, gt=0)
    probe_matrix: bool = False
    device: str | None = Field(default=None, exclude_if=lambda value: value is None)
    environment: dict[str, str] = Field(default_factory=dict, exclude_if=lambda value: not value)
    benchmark_binary: Path | None = None
    benchmark_input_tokens: int = Field(default=512, gt=0)
    ngram_lookup_tokens: int = Field(default=3, ge=1, le=1024)
    ngram_draft_tokens: int = Field(default=4, ge=1, le=1024)
    draft_model: ModelSpec | None = None
    diagnostic_metrics: bool = False
    diagnostic_debug: bool = False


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
            "threads", "batch_size", "ubatch_size", "flash_attention", "gpu_layers", "kv_cache_precision",
        }
        if extra := parameters.keys() - allowed:
            return f"Unsupported llama.cpp parameters: {', '.join(sorted(extra))}"
        if parameters.get("backend") not in {"cpu", "rocm", "vulkan", "cuda"}:
            return "llama.cpp supports CPU, ROCm, Vulkan, and CUDA in this adapter"
        if parameters.get("quantization") not in self.settings.models:
            return "The requested quantization has no configured artifact"
        decoding = parameters.get("decoding", "standard")
        if decoding not in {"standard", "ngram_simple", "draft_simple"}:
            return "Unsupported llama.cpp decoding strategy"
        if decoding != "standard" and self.settings.benchmark_binary is not None:
            return "Speculative decoding requires server timing for the whole experiment"
        if decoding == "draft_simple" and (self.settings.draft_model is None or not self._draft().path.is_file()):
            return "Draft speculative decoding requires a configured local GGUF"
        layers = parameters.get("gpu_layers", "all")
        if layers != "all" and (type(layers) is not int or layers < 0):
            return "gpu_layers must be a nonnegative integer or all"
        if "gpu_layers" in parameters and (parameters["backend"] == "cpu") != (layers == 0):
            return "GPU layer count is incompatible with the selected device"
        kv = parameters.get("kv_cache_precision", "f16")
        if kv not in {"f16", "q8_0", "q4_0"}:
            return "Unsupported KV cache precision"
        if kv != "f16" and parameters.get("flash_attention") is not True:
            return "Quantized V cache requires Flash Attention on"
        if self.settings.benchmark_binary is not None and (layers not in (0, "all") or kv != "f16"):
            return "Partial offload and quantized KV require server timing for this adapter"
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

    def _draft(self) -> ModelSpec:
        model = self.settings.draft_model
        return model.model_copy(update={"path": (self.base / model.path).resolve()})

    def _build_metadata(self, binary: Path) -> dict:
        metadata = {"server_sha256": self._digest(binary)}
        implementation = binary.with_name("libllama-server-impl.so")
        if implementation.is_file():
            metadata["server_implementation_sha256"] = self._digest(implementation)
        for backend in ("hip", "vulkan", "cuda"):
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
            decoding=parameters.get("decoding", "standard"),
            gpu_layers=parameters.get("gpu_layers", "all"),
            kv_cache_precision=parameters.get("kv_cache_precision", "f16"),
            draft_path=self._draft().path if parameters.get("decoding") == "draft_simple" else None,
            ngram_lookup_tokens=self.settings.ngram_lookup_tokens,
            ngram_draft_tokens=self.settings.ngram_draft_tokens,
            seed=self.settings.seed, timeout_s=self.settings.timeout_s,
            device=self.settings.device, environment=self.settings.environment,
        )
        return model, spec

    def preflight(self, parameters: dict) -> dict:
        model, spec = self._inputs(parameters)
        self._verify_model(model)
        if spec.draft_path:
            self._verify_model(self._draft())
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
            subprocess.run(command, stdout=output, stderr=log, timeout=spec.timeout_s, check=True,
                           **({"env": {**os.environ, **spec.environment}} if spec.environment else {}))

    def load_candidate(self, run: RunSpec, artifacts: Path, *, launcher: tuple[str, ...] = ()) -> dict:
        model, spec = self._inputs(run.parameters)
        if run.profile == "deep_profile" and self.settings.diagnostic_metrics:
            spec = spec.model_copy(update={"diagnostic_metrics": True,
                                           "diagnostic_debug": self.settings.diagnostic_debug})
        self._verify_model(model)
        if spec.draft_path:
            self._verify_model(self._draft())
        self._runtime = LlamaCppRuntime(spec)
        capabilities = self._runtime.capabilities()
        build = self._build_metadata(spec.binary)
        if self.settings.benchmark_binary is not None and run.profile in {"benchmark", "confirmation_benchmark"}:
            self._benchmark(model, spec, run.warmups, capabilities["device"], artifacts)
        log = artifacts / "llama-server.log"
        self._runtime.load(model, spec, log, launcher=launcher)
        startup = log.read_text(encoding="utf-8")
        offload = verify_layer_offload(startup, capabilities["device"], spec.gpu_layers, draft=bool(spec.draft_path))
        speculative = {}
        if spec.decoding != "standard":
            if f"adding speculative implementation '{spec.decoding.replace('_', '-')}'" not in startup:
                raise RuntimeError(f"llama-server did not initialize {spec.decoding}")
            speculative = {"speculative": {
                "mode": spec.decoding, "draft_tokens": spec.ngram_draft_tokens,
            }}
            if spec.draft_path:
                speculative["speculative"]["draft_model"] = self._draft().model_dump(mode="json")
            else:
                speculative["speculative"]["lookup_tokens"] = spec.ngram_lookup_tokens
        return {
            **capabilities, "pid": self._runtime._process.pid, "build": build,
            **({"server_pid": self._runtime._profiled_server_pid()} if spec.diagnostic_metrics else {}),
            "model_id": model.model_id, "model_revision": model.revision,
            "offloaded_layers": list(offload) if offload else None,
            "model_artifact": model.model_dump(mode="json"), "protocol": "single_stream_chat_no_prompt_cache_v1",
            "generation": {"seed": spec.seed, "context_capacity_tokens": spec.context_capacity_tokens,
                           "max_output_tokens": spec.max_output_tokens, "threads": spec.threads},
            **speculative,
        }

    def infer(self, sample, emit):
        return self._runtime.stream(sample, emit)

    def unload(self):
        if self._runtime is not None:
            try:
                self._runtime.unload()
            finally:
                self._runtime = None
