#!/usr/bin/env bash
set -euo pipefail
stage=${1:?stage required}
out=/data/cf/research/qualification/qwen4-runtime-fix-20261208
prior=/data/cf/research/qualification/qwen4-onboarding-20261208
revision=d9fdc03b8f4b7848a272fe196297f2e7c38ff630
qwen4_base=74e7f44650e264c311e777cd894e24f9847dc050
hf_revision=c93e56b88723044caa5fb44d752795e41f7a0cc8
venv=/opt/venvs/rocm102-venv
python=$venv/bin/python
sdk=$("$python" -c 'import sysconfig; from pathlib import Path; print(Path(sysconfig.get_path("purelib")) / "_rocm_sdk_devel")')
bin=$out/build/bin
plans=$out/corrected-plans
script=$PWD/research/results/qwen4_onboarding/qualify-runtime.sh
export PATH="$venv/bin:$PATH"
mkdir -p "$out"
if [[ -n ${SLURM_JOB_ID:-} ]]; then
    trap 'rc=$?; if (( rc )); then printf "FAILED %s job=%s exit=%s\n" "$stage" "$SLURM_JOB_ID" "$rc" >> "$out/terminal-events.txt"; fi' EXIT
fi

managed() {
    bash boot.sh experiment research-db --format json "$@"
}

enqueue() {
    local next=$1 dependency=$2 cpus=${3:-1} memory=${4:-2G} duration=${5:-00:25:00}
    sbatch --parsable --partition=shared --cpus-per-task="$cpus" --mem="$memory" \
        --time="$duration" --chdir="$PWD" --job-name="qwen4-$next" \
        --dependency="$dependency" --output="$out/$next-%j.log" "$script" "$next" |
        cut -d ';' -f 1 | tee "$out/$next.job"
}

prepare() {
    local name=$1 mode=${2:-slurm}
    mkdir -p "$plans"
    "$python" "$PWD/research/results/qwen4_onboarding/runtime-qualification.py" freeze "$prior" "$out" "$name" "$plans" "$mode"
    bash boot.sh experiment research-plan --spec "$plans/$name-spec.json" \
        --deployment "$plans/$name-deployment.json" --out "$plans/$name-plan.json" > "$plans/$name-compile.json"
}

launch() {
    local name=$1 port=$2 next=$3 digest slot job
    if [[ ! -s "$plans/$name-compile.json" ]]; then
        prepare "$name"
    fi
    digest=$(jq -er '.digest' "$plans/$name-compile.json")
    managed plan-slot --experiment 595bf26e202e45b78c0d600cd239d657 \
        --definition "$plans/$name-slot-definition.json" --plan "$plans/$name-plan.json" \
        --digest "$digest" > "$out/$name-slot.json"
    slot=$(jq -er '.id' "$out/$name-slot.json")
    managed submit --slot "$slot" --port "$port" --allow-setup-generation > "$out/$name-attempt.json"
    job=$(jq -er '.scheduler.job_id' "$out/$name-attempt.json")
    enqueue "$next" "afterany:$job"
}

receipt() {
    local name=$1 attempt
    attempt=$(jq -er '.id' "$out/$name-attempt.json")
    managed status --attempt "$attempt" > "$out/$name-status.json"
}

verify_gpu() {
    local name=$1 status attempt output gate
    receipt "$name"
    status=$out/$name-status.json
    jq -e '.items | length == 1 and .[0].execution == "succeeded" and .[0].publication == "complete"' "$status"
    attempt=$(jq -er '.id' "$out/$name-attempt.json")
    output=$(jq -er '.items[0].output' "$status")
    gate=/data/cf/research/$output/research_interface/$attempt/v0-r0/gate.json
    cp "$gate" "$out/$name-gate.json"
    jq -e --arg venv "$venv" '
        .status == "verified" and .placement_evidence == "device residency"
        and .setup_completion_tokens > 0 and .rocm_runtime.venv == $venv
        and (.rocm_runtime.mapped_libraries | length > 0)
        and (.model_shard_mappings | length == 3)
    ' "$out/$name-gate.json"
}

local_smoke() (
    local phase=$1 model pid ready=0
    local result="$out/local-$phase${QWEN4_LOCAL_SUFFIX:-}"
    local -a args
    "$venv/bin/amd-smi" process > "$out/local-gpu-precheck.txt"
    if grep -q 'PID:' "$out/local-gpu-precheck.txt" || [[ -n "$(squeue -h -t RUNNING)" ]]; then
        printf '%s\n' 'GPU occupied; local smoke deferred.' >&2
        return 75
    fi
    [[ -z "$(ss -Hln sport = :18882)" ]] || return 75
    model=$(jq -er '.workload.model.artifact' "$plans/$phase-spec.json")
    mapfile -t args < <(jq -er '.engine.launch.args[]' "$plans/$phase-deployment.json")
    mkdir "$result"
    GGML_CUDA_DISABLE_GRAPHS=1 "$bin/llama-server" --host 127.0.0.1 --port 18882 \
        -m "$model" -ngl 99 -np 1 --log-verbose "${args[@]}" > "$result/server.log" 2>&1 &
    pid=$!
    trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
    for ((i = 0; i < 120; i++)); do
        kill -0 "$pid" || return 1
        if curl -fsS --max-time 2 http://127.0.0.1:18882/health > "$result/health.json" 2>/dev/null; then
            ready=1
            break
        fi
        sleep 1
    done
    (( ready ))
    awk '/libamdhip64|libhsa-runtime64|libggml-hip/ {print $NF}' "/proc/$pid/maps" |
        sort -u > "$result/mapped-libraries.txt"
    for library in libamdhip64 libhsa-runtime64; do
        grep -Eq "^$venv/.*/$library" "$result/mapped-libraries.txt"
    done
    if [[ "$phase" == short ]]; then
        local_chat '{"messages":[{"role":"user","content":"Name the capital of France in one short sentence."}],"temperature":0,"max_tokens":32,"cache_prompt":false}' \
            > "$result/response.json"
        jq -e '.usage.prompt_tokens > 0 and .usage.completion_tokens > 0
              and (.choices[0].message.content | ascii_downcase | contains("paris"))' "$result/response.json"
    else
        grep -E 'n_ctx(_seq|_per_seq|_slot)?[[:space:]]*=[[:space:]]*32768' "$result/server.log" > "$result/capacity.txt"
        local_context_checks "$result"
    fi
    "$venv/bin/amd-smi" process --pid "$pid" --json > "$result/gpu-process.json"
    grep -Ei 'offloaded [1-9][0-9]*/[1-9][0-9]* layers|ROCm0 model buffer' "$result/server.log" > "$result/offload.txt"
)

local_chat() {
    curl -fsS --max-time 120 http://127.0.0.1:18882/v1/chat/completions \
        -H 'Content-Type: application/json' -d "$1"
}

local_context_checks() {
    local result=$1 request
    request='{"messages":[{"role":"user","content":"Reply with the word amber only."}],"temperature":0,"max_tokens":24,"cache_prompt":true}'
    local_chat "$request" > "$result/initial.json"
    local_chat "$request" > "$result/repeat.json"
    local_chat '{"messages":[{"role":"user","content":"Reply with the word cobalt only."}],"temperature":0,"max_tokens":24,"cache_prompt":false}' \
        > "$result/reset.json"
    jq -e -s '
        all(.usage.completion_tokens > 0) and
        .[0].choices[0].message.content == .[1].choices[0].message.content and
        (.[0].choices[0].message.content | ascii_downcase | contains("amber")) and
        .[1].usage.prompt_tokens_details.cached_tokens > .[0].usage.prompt_tokens_details.cached_tokens and
        .[2].usage.prompt_tokens_details.cached_tokens == 0 and
        (.[2].choices[0].message.content | ascii_downcase | contains("cobalt"))
    ' "$result"/{initial,repeat,reset}.json > "$result/cache-and-reset.json"
    local_chat '{"messages":[{"role":"user","content":"Call lookup with term Paris."}],"temperature":0,"max_tokens":96,"cache_prompt":false,"tools":[{"type":"function","function":{"name":"lookup","description":"Look up a term.","parameters":{"type":"object","properties":{"term":{"type":"string"}},"required":["term"],"additionalProperties":false}}}],"tool_choice":"required"}' \
        > "$result/tool-call.json"
    jq -e '.choices[0] | .finish_reason == "tool_calls"
        and (.message.tool_calls | length == 1 and .[0].type == "function"
             and .[0].function.name == "lookup" and (.[0].function.arguments | fromjson | .term == "Paris"))' \
        "$result/tool-call.json" > "$result/tool-call-check.json"
}

local_sessions() {
    local name port digest slot
    local plans=$out/local-session-plans
    for name in agentdojo mlperf-da; do
        "$venv/bin/amd-smi" process > "$plans/$name-gpu-precheck.txt"
        if grep -q 'PID:' "$plans/$name-gpu-precheck.txt" || [[ -n "$(squeue -h -t RUNNING)" ]]; then
            printf 'GPU occupied before %s; session deferred.\n' "$name" >&2
            return 75
        fi
        port=18884
        [[ "$name" != mlperf-da ]] || port=18885
        digest=$(jq -er '.digest' "$plans/$name-compile.json")
        managed plan-slot --experiment 595bf26e202e45b78c0d600cd239d657 \
            --definition "$plans/$name-slot-definition.json" --plan "$plans/$name-plan.json" \
            --digest "$digest" > "$plans/$name-slot.json"
        slot=$(jq -er '.id' "$plans/$name-slot.json")
        managed run --slot "$slot" --port "$port" --allow-setup-generation > "$plans/$name-attempt.json"
    done
    jq -e -s 'length == 2 and all(.execution == "succeeded" and .publication == "complete")' \
        "$plans"/{agentdojo,mlperf-da}-attempt.json > "$plans/qualification.json"
}

case "$stage" in
    prepare-local-sessions)
        plans=$out/local-session-plans
        for name in agentdojo mlperf-da; do
            prepare "$name" local
        done
        ;;
    local-short)
        local_smoke short
        local_smoke context32k
        local_sessions
        ;;
    prepare)
        for name in short context32k agentdojo mlperf-da; do
            prepare "$name"
        done
        ;;
    build)
        test -x "$sdk/lib/llvm/bin/clang++"
        git init "$out/src"
        git -C "$out/src" fetch --no-tags --depth=128 https://github.com/ggml-org/llama.cpp.git "$revision"
        git -C "$out/src" checkout --detach FETCH_HEAD
        test "$(git -C "$out/src" rev-parse HEAD)" = "$revision"
        git -C "$out/src" merge-base --is-ancestor "$qwen4_base" HEAD
        export ROCM_PATH="$sdk" HIP_PATH="$sdk"
        cmake -S "$out/src" -B "$out/build" -G Ninja \
            -DCMAKE_BUILD_TYPE=Release -DCMAKE_HIP_COMPILER="$sdk/lib/llvm/bin/clang++" \
            -DCMAKE_HIP_COMPILER_ROCM_ROOT="$sdk" -DCMAKE_PREFIX_PATH="$sdk;$sdk/lib/cmake" \
            -DCMAKE_BUILD_RPATH="$sdk/lib;$sdk/lib/llvm/lib/clang/24/lib/x86_64-unknown-linux-gnu" \
            -DGGML_HIP=ON -DGGML_HIP_NO_VMM=ON -DAMDGPU_TARGETS=gfx1151 \
            -DGGML_NATIVE=OFF -DBUILD_SHARED_LIBS=ON -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF \
            -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TOOLS=ON
        cmake --build "$out/build" --parallel "${SLURM_CPUS_PER_TASK:?}" --target llama-server llama-tokenize
        sha256sum "$bin/llama-server" "$bin/llama-tokenize" "$bin/libggml-hip.so" > "$out/runtime.sha256"
        git -C "$out/src" log -1 --format=fuller > "$out/upstream-revision.txt"
        ;;
    vocab)
        mkdir "$out/qwen4_reference"
        for file in tiktoken.model tokenization_qwen4.py encoding_qwen4.py tokenizer_config.json; do
            path="Qwen/Qwen4-35B-A3B/resolve/$hf_revision/$file"
            if ! curl -fLsS --retry 1 --max-time 60 "https://huggingface.co/$path" -o "$out/qwen4_reference/$file"; then
                curl -fLsS --retry 1 --max-time 60 "https://hf-mirror.com/$path" -o "$out/qwen4_reference/$file"
                printf '%s %s\n' "$file" "https://hf-mirror.com/$path" >> "$out/tokenizer-sources.txt"
            else
                printf '%s %s\n' "$file" "https://huggingface.co/$path" >> "$out/tokenizer-sources.txt"
            fi
        done
        sha256sum "$out"/qwen4_reference/* > "$out/tokenizer.sha256"
        "$python" -m pip install --disable-pip-version-check --retries 2 --timeout 20 \
            --target "$out/tokenizer-deps" 'transformers==5.24.0' 'tiktoken==0.12.0' blobfile
        ;;&
    vocab|vocab-retry)
        model=$(jq -er '.workload.model.artifact' "$prior/smoke-spec.json")
        PYTHONPATH="$out/tokenizer-deps:$out" "$python" "$PWD/research/results/qwen4_onboarding/runtime-qualification.py" \
            vocab "$out" "$model"
        ;;
    short)
        jq -e 'length > 0 and all(.reference_ids == .gguf_ids)' "$out/tokenizer-parity.json"
        launch short 18882 check-short
        ;;
    check-short)
        verify_gpu short
        launch context32k 18883 check-context
        ;;
    check-context)
        verify_gpu context32k
        attempt=$(jq -er '.id' "$out/context32k-attempt.json")
        output=$(jq -er '.items[0].output' "$out/context32k-status.json")
        run=/data/cf/research/$output/research_interface/$attempt/v0-r0
        grep -E 'n_ctx(_seq|_per_seq)?[[:space:]]*=[[:space:]]*32768' "$run/server.log" > "$out/context32k-capacity.txt"
        jq -e -s '
          length == 3 and all(.output.token_count > 0)
          and .[0].output.text == .[1].output.text
          and (.[0].output.text | ascii_downcase | contains("amber"))
          and (.[2].output.text | ascii_downcase | contains("cobalt"))
        ' "$run"/request-{1,2,3}.result.json > "$out/context32k-state.json"
        launch agentdojo 18884 check-agentdojo
        ;;
    check-agentdojo)
        receipt agentdojo
        launch mlperf-da 18885 final
        ;;
    final)
        receipt mlperf-da
        jq -r '.items[] | "MLPerf execution=\(.execution) publication=\(.publication)"' "$out/mlperf-da-status.json" >> "$out/terminal-events.txt"
        ;;
    *)
        exit 64
        ;;
esac
