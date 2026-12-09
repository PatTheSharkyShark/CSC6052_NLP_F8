#!/usr/bin/env bash
set -euo pipefail
base="$(cd "$(dirname "$0")" && pwd)/standalone"
bin=/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin
model=/data/models/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf
test -z "$(ss -Hln 'sport = :18886')"
test -z "$(squeue -h -t RUNNING)"
/opt/venvs/rocm102-venv/bin/amd-smi process --json | tee "$base/gpu-before.json" | python3 -c 'import json,sys; assert all(x["process_list"]==[{"process_info":"No running processes detected"}] for x in json.load(sys.stdin))'
env -u LD_LIBRARY_PATH GGML_CUDA_DISABLE_GRAPHS=1 "$bin/llama-server" --host 127.0.0.1 --port 18886 \
 --alias qwen4-35b-a3b -m "$model" -ngl 99 -np 1 -c 2048 -b 2048 -ub 512 \
 --no-cache-prompt --reasoning-budget 0 --no-mmproj --fit off --spec-type none --log-verbose > "$base/server.log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
ready=0
for ((i=0;i<180;i++)); do
  kill -0 "$pid" || break
  if curl -fsS --max-time 2 http://127.0.0.1:18886/health > "$base/health.json" 2>/dev/null; then ready=1; break; fi
  sleep 1
done
(( ready ))
awk '/libamdhip64|libhsa-runtime64|libggml-hip|libllama|libggml|libmtmd/ {print $NF}' "/proc/$pid/maps" | sort -u > "$base/mapped-libraries.txt"
curl -fsS --max-time 120 http://127.0.0.1:18886/v1/chat/completions -H 'Content-Type: application/json' \
 -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Name the capital of France in one short sentence."}],"temperature":0,"max_tokens":32,"cache_prompt":false}' > "$base/short-response.json"
kill "$pid"; wait "$pid" || true
trap - EXIT
! kill -0 "$pid" 2>/dev/null
grep 'offloaded 41/41' "$base/server.log"
grep '/opt/venvs/rocm102-venv/.*libamdhip64' "$base/mapped-libraries.txt"
grep '/opt/venvs/rocm102-venv/.*libhsa-runtime64' "$base/mapped-libraries.txt"
python3 - "$base/short-response.json" <<'PY'
import json,sys
choice=json.load(open(sys.argv[1]))["choices"][0]
assert choice["finish_reason"]=="stop" and "Paris" in choice["message"]["content"]
print(choice["message"]["content"])
PY
