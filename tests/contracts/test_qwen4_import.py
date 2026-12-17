from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from edgellm.core.schema import ExperimentSpec
from edgellm.explorer import qwen4_artifacts
from edgellm.explorer.local_advisor import AdvisorSettings
from edgellm.runtimes.llamacpp import LlamaCppRuntime, LlamaLaunchSettings


def test_split_pin_caches_all_identities_and_rejects_untrusted_manifest(tmp_path, monkeypatch):
    root = tmp_path / "model"
    root.mkdir()
    runtime = tmp_path / "bin"
    runtime.mkdir()
    binary = runtime / "llama-server"
    binary.write_bytes(b"fixture")
    parts = []
    for index, name in enumerate(qwen4_artifacts.SHARDS):
        data = bytes([index]) * 100
        (root / name).write_bytes(data)
        parts.append({"name": name, "size": len(data), "sha256": sha256(data).hexdigest()})
    manifest = root / "upstream-manifest.json"
    manifest.write_text(json.dumps({"id": "fixture", "sha": "pin", "files": parts}))
    monkeypatch.setattr(qwen4_artifacts, "MODEL_DIR", root)
    monkeypatch.setattr(qwen4_artifacts, "RUNTIME_DIR", runtime)
    monkeypatch.setattr(qwen4_artifacts, "RUNTIME_HASHES", {"llama-server": sha256(b"fixture").hexdigest()})
    monkeypatch.setattr(qwen4_artifacts, "MANIFEST_SHA256", sha256(manifest.read_bytes()).hexdigest())
    model = SimpleNamespace(model_id="fixture", revision="pin", path=root / parts[0]["name"],
                            sha256=parts[0]["sha256"])
    cached = qwen4_artifacts.verify_qwen4_artifacts(model, binary, manifest, None)
    assert qwen4_artifacts.verify_qwen4_artifacts(model, binary, manifest, cached) is cached
    for part in parts[1:]:
        shard = root / part["name"]
        old = shard.read_bytes()
        shard.write_bytes(b"x" * len(old))
        with pytest.raises(ValueError, match="shard identity mismatch"):
            qwen4_artifacts.verify_qwen4_artifacts(model, binary, manifest, cached)
        shard.write_bytes(old)
    external = tmp_path / "outside"
    external.write_bytes((root / parts[-1]["name"]).read_bytes())
    (root / parts[-1]["name"]).unlink()
    (root / parts[-1]["name"]).symlink_to(external)
    with pytest.raises(ValueError, match="outside its model directory"):
        qwen4_artifacts.verify_qwen4_artifacts(model, binary, manifest, cached)
    manifest.write_text("{}")
    with pytest.raises(ValueError, match="trusted manifest"):
        qwen4_artifacts.verify_qwen4_artifacts(model, binary, manifest, cached)


def test_qwen4_private_runtime_environment_and_exact_argv(tmp_path, monkeypatch):
    specs = LlamaLaunchSettings(binary=tmp_path/"llama-server", revision="a"*40, backend="rocm",
                               context_capacity_tokens=65536, max_output_tokens=4096, seed=42, timeout_s=10)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/unqualified/libs")
    monkeypatch.setenv("GGML_CUDA_DISABLE_GRAPHS", "0")
    received = []
    process = SimpleNamespace(poll=lambda: None, terminate=lambda: None, wait=lambda **kw: 0)
    def popen(argv, **kwargs):
        received.append((argv,kwargs["env"]))
        return process

    monkeypatch.setattr("edgellm.runtimes.llamacpp.subprocess.Popen", popen)
    runtime = LlamaCppRuntime(specs, launch_profile="qwen4_qualified")
    runtime._device = "ROCm0"
    monkeypatch.setattr(runtime,"_request",lambda *args,**kwargs:(200,{}))
    runtime.load(SimpleNamespace(path=tmp_path/"fixture.gguf"),specs,tmp_path/"qwen4.log")
    runtime.unload()
    argv, child_env = received[0]
    assert argv[2].endswith(".sock")
    for flag,value in {"-ngl":"99","-np":"1","-c":"65536","-b":"2048","-ub":"512",
                       "--reasoning-budget":"0","--fit":"off","--spec-type":"none"}.items():
        assert argv.count(flag)==1 and argv[argv.index(flag)+1]==value
    assert "--no-cache-prompt" in argv and "--no-mmproj" in argv
    assert not {"--reasoning","--rope-scaling","--threads","--device"}.intersection(argv)
    assert child_env["GGML_CUDA_DISABLE_GRAPHS"]=="1" and "LD_LIBRARY_PATH" not in child_env
    assert runtime._json_completion_body("frozen",{})["cache_prompt"] is False
    import os
    assert os.environ["LD_LIBRARY_PATH"]=="/unqualified/libs" and os.environ["GGML_CUDA_DISABLE_GRAPHS"]=="0"
    legacy=LlamaCppRuntime(specs)
    assert "cache_prompt" not in legacy._json_completion_body("frozen",{})


def test_resolved_qwen4_qualification_context_and_preserved_benchmark():
    base=Path("configs/experiments")
    old=ExperimentSpec.from_file(base/"feedback_12c_final_smoke.yaml").model_dump()
    new=ExperimentSpec.from_file(base/"feedback_12d_qwen4_smoke.yaml").model_dump()
    advisor=AdvisorSettings.model_validate(new["search"]["settings"]["advisor"])
    assert advisor.yarn_original_context_tokens is None
    assert advisor.context_capacity_tokens==65536 and advisor.max_output_tokens==4096
    with pytest.raises(ValueError,match="qualified Qwen4"):
        AdvisorSettings.model_validate({**advisor.model_dump(), "context_capacity_tokens":131072})
    assert AdvisorSettings.model_validate(old["search"]["settings"]["advisor"]).launch_profile=="default"
    for spec in (old,new):
        spec.pop("experiment_id")
        spec["search"]["settings"].pop("advisor")
    assert old==new


@pytest.mark.parametrize("allocation,other,busy,error", [
    ("42", "", False, None),
    ("42", "43 {uid}", False, "Slurm"),
    ("42", "42 99999999", False, "Slurm"),
    (None, "", False, "Slurm"),
    ("42", "", True, "APU"),
])
def test_advisor_allocation_guard(monkeypatch, allocation, other, busy, error):
    import os
    from edgellm.explorer import local_advisor

    if allocation:
        monkeypatch.setenv("SLURM_JOB_ID", allocation)
    else:
        monkeypatch.delenv("SLURM_JOB_ID", raising=False)
    monkeypatch.setattr(local_advisor.shutil, "which", lambda name: name)

    def run(cmd, **kwargs):
        if cmd[0] == "squeue":
            assert cmd[-1] == "%A %U"
            return SimpleNamespace(stdout=f"42 {os.getuid()}\n" + other.format(uid=os.getuid()))
        processes = [{"pid": 123}] if busy else [{"process_info": "No running processes detected"}]
        return SimpleNamespace(stdout=json.dumps([{"process_list": processes}]))

    monkeypatch.setattr(local_advisor.subprocess, "run", run)
    if error:
        with pytest.raises(RuntimeError, match=error):
            local_advisor._qwen4_gpu_processes(require_idle=True)
    else:
        assert local_advisor._qwen4_gpu_processes(require_idle=True)
