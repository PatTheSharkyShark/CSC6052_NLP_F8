from pathlib import Path
from types import SimpleNamespace

import pytest

from edgellm.collectors.nvidia import NvidiaSettings, NvidiaTelemetry
from edgellm.core.schema import ModelSpec
from edgellm.runtimes.llamacpp import LlamaCppRuntime, LlamaLaunchSettings, verify_layer_offload


def test_cuda_requires_discovered_device_and_honors_explicit_selection(monkeypatch):
    revision = "abcdef0" + "0" * 33
    settings = LlamaLaunchSettings(binary=Path("llama-server"), revision=revision, backend="cuda",
                                  device="CUDA1", context_capacity_tokens=32768, max_output_tokens=256,
                                  seed=42, timeout_s=120)
    runtime = LlamaCppRuntime(settings)
    devices = "ROCm0: AMD\n  CUDA0: NVIDIA\n  CUDA1: NVIDIA\n"
    monkeypatch.setattr(runtime, "_inspect", lambda option: revision if option == "--version" else devices)
    assert runtime.capabilities()["device"] == "CUDA1"
    devices = "ROCm0: AMD\n Vulkan0: AMD\n"
    with pytest.raises(ValueError, match="cuda devices matching CUDA1"):
        runtime.capabilities()


def test_nvidia_probe_and_non_cuda_routing(monkeypatch, tmp_path):
    collector = NvidiaTelemetry(NvidiaSettings(device="GPU-exact"), tmp_path)

    def response(args, **kwargs):
        assert args[:3] == ["nvidia-smi", "--id", "GPU-exact"]
        return SimpleNamespace(stdout="GPU-exact, 12, 20, 32, 44, 1234\n")

    monkeypatch.setattr("edgellm.collectors.nvidia.subprocess.run", response)
    assert collector.probe()["uuid"] == "GPU-exact"
    collector.prepare(SimpleNamespace(parameters={"backend": "vulkan"}), tmp_path)
    collector.start()
    assert collector.stop() == ()
    collector.validate_artifacts()
    assert "UNAVAILABLE" in (tmp_path / "collector.json").read_text()


def test_cuda_launch_command_keeps_requested_device_and_offload(monkeypatch, tmp_path):
    settings = LlamaLaunchSettings(binary=tmp_path / "server", revision="0" * 40, backend="cuda",
                                  device="CUDA1", environment={"CUDA_VISIBLE_DEVICES": "4,7"},
                                  context_capacity_tokens=32768, max_output_tokens=256,
                                  gpu_layers=12, seed=42, timeout_s=120)
    runtime = LlamaCppRuntime(settings)
    monkeypatch.setattr(runtime, "_inspect", lambda option: "0000000" if option == "--version"
                        else "CUDA0: NVIDIA\nCUDA1: NVIDIA")
    monkeypatch.setattr(runtime, "_request", lambda *args, **kwargs: (200, {}))
    launched = {}

    def popen(command, **kwargs):
        launched.update(command=command, env=kwargs["env"])
        return SimpleNamespace(poll=lambda: None)

    monkeypatch.setattr("edgellm.runtimes.llamacpp.subprocess.Popen", popen)
    model = ModelSpec(model_id="model", artifact_repo="fixture", revision="r1",
                      quantization="Q4_K_M", path=tmp_path / "model.gguf", sha256="0" * 64)
    runtime.capabilities()
    try:
        runtime.load(model, settings, tmp_path / "server.log")
        command = launched["command"]
        assert command[command.index("--device") + 1] == "CUDA1"
        assert command[command.index("--gpu-layers") + 1] == "12"
        assert launched["env"]["CUDA_VISIBLE_DEVICES"] == "4,7"
        assert verify_layer_offload("using device CUDA1\noffloaded 12/25 layers to GPU", "CUDA1", 12) == (12, 25)
        with pytest.raises(RuntimeError, match="model-layer offload"):
            verify_layer_offload("using CPU", "CUDA1", 12)
    finally:
        runtime._socket_dir.cleanup()
