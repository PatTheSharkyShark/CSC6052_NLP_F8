"""Identity checks for the single qualified split Advisor deployment."""
import hashlib
import json
from pathlib import Path

MODEL_DIR = Path("/data/models/Qwen4-35B-A3B-GGUF")
RUNTIME_DIR = Path("/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin")
RUNTIME_REVISION = "d9fdc03b8f4b7848a272fe196297f2e7c38ff630"
MODEL_REVISION = "a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11"
MODEL_ID = "ggml-org/Qwen4-35B-A3B-GGUF"
MANIFEST_SHA256 = "0555af58c36d75d7190a188ee9ee46f1f921eef179e9d4695b5c728812ffc380"
RUNTIME_HASHES = {
    "llama-server": "b127b65c98a831293481bc6366dec82f9b91fce05aaa668462a7f3b4cf9b35da",
    "llama-tokenize": "fc0239e491d60d0667d14fa1703d713257f57a03fade0e803a94fb3d9b8121e9",
    "libggml-hip.so": "677e316c6a6dfbc81aa83e660cb4cdcd3f8b65bc74273c9c5d93ed92298fe8fa",
}
SHARDS = tuple(f"Qwen4-35B-A3B-Q4_K_M-{number:05}-of-00003.gguf" for number in range(1, 4))


def _identity(path):
    stat = path.stat()
    return (str(path.resolve()), stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def _sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_qwen4_artifacts(model, binary, manifest, cached):
    raw = manifest.read_bytes()
    if hashlib.sha256(raw).hexdigest() != MANIFEST_SHA256:
        raise ValueError("Qwen4 shard manifest does not match the supplied trusted manifest")
    pin = json.loads(raw)
    root = MODEL_DIR.resolve()
    items = pin["files"]
    if (pin["id"] != model.model_id or pin["sha"] != model.revision
            or tuple(row["name"] for row in items) != SHARDS
            or model.path != root / SHARDS[0] or model.sha256 != items[0]["sha256"]
            or binary != RUNTIME_DIR / "llama-server"):
        raise ValueError("Qwen4 model, runtime or shard manifest does not match the qualified deployment")
    shards = [root / name for name in SHARDS]
    if any(path.resolve().parent != root for path in shards):
        raise ValueError("Qwen4 shard resolves outside its model directory")
    files = [manifest, *shards, *(RUNTIME_DIR / name for name in RUNTIME_HASHES)]
    identity = tuple(_identity(path) for path in files)
    if cached is not None and cached[0] == identity:
        return cached
    for path,row in zip(shards,items,strict=True):
        if path.stat().st_size != row["size"] or _sha(path) != row["sha256"]:
            raise ValueError(f"Qwen4 shard identity mismatch: {path}")
    for name, sha in RUNTIME_HASHES.items():
        if _sha(RUNTIME_DIR / name) != sha:
            raise ValueError(f"Qwen4 runtime identity mismatch: {name}")
    if tuple(_identity(path) for path in files) != identity:
        raise ValueError("Qwen4 artifacts changed during identity validation")
    return identity, {"model_revision":model.revision,"manifest_sha256":MANIFEST_SHA256,
                      "runtime_sha256":RUNTIME_HASHES,
                      "shards":[{**row,"resolved_path":str(path.resolve())}
                                for row,path in zip(items,shards,strict=True)]}
