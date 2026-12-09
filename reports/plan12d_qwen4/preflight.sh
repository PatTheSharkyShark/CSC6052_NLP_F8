#!/usr/bin/env bash
set -euo pipefail
base="$(cd "$(dirname "$0")" && pwd)"
bin=/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin
venv=/opt/venvs/rocm102-venv
modeldir=/data/models/Qwen4-35B-A3B-GGUF
sha256sum -c "$base/reuse/runtime.sha256"
cmp "$base/reuse/upstream-manifest.json" "$modeldir/upstream-manifest.json"
python3 - "$base" "$modeldir" <<'PY'
import hashlib,json,sys
from pathlib import Path
root,model=map(Path,sys.argv[1:])
p=root/'reuse/upstream-manifest.json'
m=json.loads(p.read_text())
assert m['sha']=='a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11' and len(m['files'])==3
for row in m['files']:
    f=model/row['name']
    assert f.resolve().parent==model.resolve() and f.stat().st_size==row['size']
    with f.open('rb') as stream:
        actual=hashlib.file_digest(stream,'sha256').hexdigest()
    assert actual==row['sha256']
    print(actual,f.stat().st_size,f.resolve())
    row['resolved_path']=str(f.resolve())
m['manifest_sha256']=hashlib.sha256(p.read_bytes()).hexdigest()
m['runtime']=[]
for line in (root/'reuse/runtime.sha256').read_text().splitlines():
    digest, filename = line.split(maxsplit=1)
    runtime = Path(filename)
    m['runtime'].append({'path':str(runtime), 'resolved_path':str(runtime.resolve()),
                         'size':runtime.stat().st_size, 'sha256':digest})
(root/'artifact_manifest.json').write_text(json.dumps(m,indent=2)+'\n')
PY
env -u LD_LIBRARY_PATH GGML_CUDA_DISABLE_GRAPHS=1 "$bin/llama-server" --version
env -u LD_LIBRARY_PATH GGML_CUDA_DISABLE_GRAPHS=1 "$bin/llama-server" --help > "$base/server-help.txt"
env -u LD_LIBRARY_PATH ldd "$bin/llama-server"
"$venv/bin/amd-smi" process
ss -Hln 'sport = :18886'
if command -v squeue >/dev/null; then squeue -h -t RUNNING; fi
