# 12d-A — Import the qualified local Qwen4 runtime into the NLP Advisor

**Status:** implementation instruction, not a claim of completion. Scope: Qwen4 import and qualification only. No storage deletion, test consolidation, unrelated refactoring, new trace infrastructure or benchmark runtime upgrade. Read `Qwen4_Reuse_Guide_20261208.zip` and the current 12c-Final source before editing. The exact local paths and hashes below come from that reuse package; the suggested new Advisor settings are an implementation contract, not existing schema fields.

## 0. Required outcome

Use the already installed Qwen4 runtime and model directly, under the existing `LocalAdvisor` lifecycle. The existing Qwen3 Advisor must remain selectable. A new experiment configuration selects Qwen4; the pinned benchmark runtime is unchanged. A complete import requires a real `EvidenceParameterReplyV2` response from the Qwen4 process, existing validation of its proposals, and at least one actual new hardware measurement resulting from an accepted Qwen4 anchor. Do not confuse a working generic chat endpoint with a working Advisor. Negative model quality is a valid outcome, not a reason to rewrite the framework.

## 1. Fixed artifacts — do not download, rebuild or copy weights

| Item | Value |
|---|---|
| Runtime directory | `/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin` |
| Server | `llama-server` in that directory |
| Runtime revision | `d9fdc03b8f4b7848a272fe196297f2e7c38ff630` |
| ROCm environment | `/opt/venvs/rocm102-venv` |
| GPU target | gfx1151 |
| Model repository | `ggml-org/Qwen4-35B-A3B-GGUF` |
| Model revision | `a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11` |
| Model directory | `/data/models/Qwen4-35B-A3B-GGUF` |
| First shard passed to -m | `Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf` |
| Manifest | `upstream-manifest.json` (in model directory and supplied reuse ZIP) |

Qualified 41/41 layer offload; 32,768 slot initialization with a short prompt, not a full-length 32K input. Existing tool-call qualification does not establish Advisor JSON Schema support. The qualified launch had reasoning budget zero and graphs disabled. No 64K/128K qualification is claimed by the reuse guide.

### 1.1 Read-only preflight from NLP repository

Extract the reuse ZIP to a fresh review directory. Run these commands before a model launch, archive stdout/stderr. Check all paths against the package; do not auto-discover a different model or binary. Do not launch if the APU is occupied by another experiment. Coordinate with the Research scheduler; the NLP lock alone does not protect another repository.

```bash
BIN=/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin
VENV=/opt/venvs/rocm102-venv
MODEL_DIR=/data/models/Qwen4-35B-A3B-GGUF
MODEL="$MODEL_DIR/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf"
REUSE=/absolute/path/to/extracted/Qwen4_Reuse_Guide
# Use the supplied file, not newly calculated expectations.
sha256sum -c "$REUSE/runtime.sha256"
# Expected files, lengths, and SHA-256 must match ALL three shards.
python3 - "$REUSE/upstream-manifest.json" "$MODEL_DIR" <<'PY'
import hashlib, json, sys
from pathlib import Path
m=json.loads(Path(sys.argv[1]).read_text()); root=Path(sys.argv[2])
assert m['sha']=='a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11'
assert len(m['files'])==3
for row in m['files']:
    p=root/row['name']; assert p.stat().st_size==row['size'], p
    with p.open('rb') as f: actual=hashlib.file_digest(f,'sha256').hexdigest()
    assert actual==row['sha256'], p
    print(actual,p)
PY
env -u LD_LIBRARY_PATH "$BIN/llama-server" --version
env -u LD_LIBRARY_PATH "$BIN/llama-server" --help > /tmp/qwen4-server-help.txt
env -u LD_LIBRARY_PATH ldd "$BIN/llama-server"
"$VENV/bin/amd-smi" process
ss -Hln 'sport = :18886'
# If Slurm is available, inspect running jobs; do not kill them.
command -v squeue >/dev/null && squeue -h -t RUNNING || true
```

Use a trusted manifest from the supplied ZIP as expected values, not only the locally mutable manifest. Record actual hashes, sizes, symlink targets and dependency paths. A hash check may warm model file cache; do not claim a cold-load latency afterward. Do not remove the Research qualification directory or change its files. No `sudo`, global shell configuration changes, or global ROCm upgrade.

## 2. Run the exact known-good local server before changing NLP code

Use a dedicated terminal or managed test subprocess; capture a new log. Keep the server on loopback, verify port free, and stop only the PID you started after the smoke. Start with the original 2K smoke. Then repeat with `-c 32768` if needed. Do not run any NLP benchmark simultaneously.

```bash
# Variables BIN, VENV, MODEL defined in step 1.
env -u LD_LIBRARY_PATH GGML_CUDA_DISABLE_GRAPHS=1 \
  "$BIN/llama-server" --host 127.0.0.1 --port 18886 \
  --alias qwen4-35b-a3b -m "$MODEL" \
  -ngl 99 -np 1 -c 2048 -b 2048 -ub 512 \
  --no-cache-prompt --reasoning-budget 0 --no-mmproj --fit off --spec-type none \
  --log-verbose > qwen4-standalone.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true' EXIT
# bounded readiness: stop immediately if process exits
ready=0
for ((i=0;i<180;i++)); do
  kill -0 "$pid" || break
  if curl -fsS --max-time 2 http://127.0.0.1:18886/health > qwen4-health.json 2>/dev/null; then ready=1; break; fi
  sleep 1
done
(( ready )) || { echo 'Qwen4 startup failed'; exit 1; }
awk '/libamdhip64|libhsa-runtime64|libggml-hip|libllama|libggml|libmtmd/ {print $NF}' \
  "/proc/$pid/maps" | sort -u > qwen4-mapped-libraries.txt
curl -fsS --max-time 120 http://127.0.0.1:18886/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Name the capital of France in one short sentence."}],"temperature":0,"max_tokens":32,"cache_prompt":false}' > qwen4-short-response.json
kill "$pid"; wait "$pid" || true; trap - EXIT
```

Run as a script/subshell (not paste a failing `exit` into an interactive shell). Check actual meaningful answer, finish reason, 41/41 offload, Qwen4 runtime library paths and HIP/HSA under ROCm 10.2 venv. If the server cannot initialize, stop and report log. Do not edit GGUF metadata or use old binary when `unknown pre-tokenizer type: qwen4` occurs.

## 3. Integration: extend existing code, no second Advisor

From the actual Plan 12c-Final patch:
- `src/edgellm/explorer/local_advisor.py`: `AdvisorSettings`, `LocalAdvisor.__init__`, `LocalAdvisor.propose`, `EvidenceParameterReplyV2`. The existing model-file identity check checks `self.model.path` only. Extend it for split-model manifest validation.
- `src/edgellm/runtimes/llamacpp.py`: `LlamaLaunchSettings`, `LlamaCppRuntime.load`, `capabilities`, `count_json_prompt_tokens`, `complete_json_response`, `unload`. `load` currently constructs an internal Unix socket and defaults to `--reasoning off`, and appends YaRN options conditionally. Inspect the full current code for other flags and env construction; the archive contains a patch, not the full module.
- `src/edgellm/explorer/guided.py`: keep existing V2 F0 generation, evidence resolver, legality checks, anchor and expansion behavior. No alternate pipeline.

### 3.1 Advisor-only settings

Add a narrowly scoped launch profile to `AdvisorSettings` (e.g. `launch_profile: Literal['default','qwen4_qualified']='default'`, plus `shard_manifest: Path | None = None`). Use exact field names below for new fields unless there is already an equivalent in live repo; document mapping. Do NOT create global `ModelSpec` behavioral changes for all benchmark models. Preserve existing required model fields and single-file validation for default profile. Validate Qwen4 manifest contains exactly the three expected names, sizes and SHA-256 values, matches model revision and directory; reject symlinks escaping that directory or unexpected changes; verify all parts before first inference. Cache verification by identity tuple of **all** files and manifest, not first shard alone. Manifest expected hashes must be pinned from supplied trusted guide. A digest for the first shard in `ModelSpec.sha256` is only a compatibility field and not the full model identity; archive all three digests (and manifest digest). No first-shard-only validation shortcut.

### 3.2 Launch profile behavior

Add an optional advisor-specific launch override to existing runtime; pass from `LocalAdvisor` only. The default runtime launch path must remain identical for benchmarks and Qwen3. Use existing owned Unix socket and `_request` transport if the qualified binary supports it; test against `--help` and real health, token counting and chat. Standalone TCP above is a diagnostic, not the production endpoint. Only if Unix socket is genuinely unsupported add a minimal owned loopback port transport to the existing runtime, with free-port checks and identical lifecycle; do not implement external always-on service or new client framework.

The effective Qwen4 argv must use equivalent of known-qualified flags:

```text
-m <first shard> -ngl 99 -np 1 -c <configured context>
-b 2048 -ub 512 --no-cache-prompt --reasoning-budget 0
--no-mmproj --fit off --spec-type none
```

Retain runtime socket/health/logging arguments as supported by the pinned binary. Do not inherit Qwen3's YaRN flags. Do not blindly append flags to an argv already containing conflicting `--reasoning off`, device/backend, batch, caching or context arguments. Use one effective value per option; confirm actual resolved argv and log. The source qualified profile uses `--reasoning-budget 0`, not a guessed Qwen4 reasoning-effort parameter. No model-specific fallback to CPU. Verify 41/41 GPU layers. Keep existing benchmark runtime device checks unchanged.

For each Qwen4 subprocess (including version/capabilities, tokenizer subprocess if used, and server), derive a private environment:

```python
child_env = os.environ.copy()
child_env.pop('LD_LIBRARY_PATH', None)
child_env['GGML_CUDA_DISABLE_GRAPHS'] = '1'
# If runtime helper tools require PATH, prepend /opt/venvs/rocm102-venv/bin here only.
```

Pass `env=child_env` to the owned subprocess; do not mutate `os.environ`, global PATH or the benchmark launcher. Original build has absolute RUNPATH; use in place, not a copy of only `llama-server` (31 KiB wrapper around shared libraries). Capture actual process maps; if library resolution differs from qualification, stop and diagnose. Never mix ROCm 10.0 and 10.2 libs silently.

Lifecycle: benchmark unload -> Qwen4 load -> actual tokenizer/template count -> structured JSON -> Qwen4 unload in `finally` -> verify process termination -> next benchmark. Serialize with existing scheduler; check other project activity before launch. Preserve existing bounded retries and cleanup on timeout/error. Use same lock scheme as existing replay (`flock results/.scheduler.lock`); avoid nested lock deadlock when scheduler itself acquires lock. Don't kill unrelated PIDs. No concurrent Advisor and benchmark.

### 3.3 New experiment config (copy, don't modify originals)

Create `configs/experiments/feedback_12d_qwen4_smoke.yaml` as below. The `AdvisorSettings` existing field names are from `selection.json` and patch. The two new fields are prescribed in §3.1. Adjust manifest path to immutable copy of supplied manifest in repo if chosen, preserving digest and root mapping.

```yaml
schema_version: "1.0"
include: [feedback_12c_final_smoke.yaml]
experiment_id: amd_feedback_12d_qwen4_smoke_v1
search:
  settings:
    advisor:
      binary: /data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin/llama-server
      revision: d9fdc03b8f4b7848a272fe196297f2e7c38ff630
      backend: rocm
      model:
        model_id: ggml-org/Qwen4-35B-A3B-GGUF
        artifact_repo: local_verified
        revision: a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11
        quantization: Q4_K_M
        path: /data/models/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf
        sha256: 3541f3a49fa532033534566924d059f408365636fb0bb7e43743e3a1868e972c
      launch_profile: qwen4_qualified
      shard_manifest: /data/models/Qwen4-35B-A3B-GGUF/upstream-manifest.json
      context_capacity_tokens: 65536
      max_output_tokens: 4096
      yarn_original_context_tokens: null
      timeout_s: 600
```

Use the 32K version of this settings object for first Advisor qualification, then 64K for matched replay. Explicitly assert inherited YaRN is null after YAML resolution. Resolve both original and new experiments and diff: only new experiment ID and Advisor-specific settings should change (except a separately named context test). Confirm pinned target/draft, Benchmark executable, 32,768/256, 1,728 legal configs, score weights, round budget, guide digest and profiles are unchanged. Keep existing Qwen3 config intact. Actual config schema validation and include merge are implementation tasks, not assumed to succeed without inspection.

## 4. Qualify real structured decisions, not generic chat

Reuse `LocalAdvisor.propose(..., response_model=EvidenceParameterReplyV2)` with actual `count_json_prompt_tokens` and production schema. Inspect `_json_completion_body` and current counting endpoint; send the actual schema through existing implementation, not a new guessed HTTP format. Verify Qwen4's chat template, schema, tokenizer count and response parser. Reserve 4096 output + existing safety margin and existing retry prefix; use actual server slot capacity, not requested context alone. Archive actual input count, server `usage`, completion content, finish/stop reason, validation results, latency, model identity and runtime args. Fail on incomplete JSON; existing bounded retry policy is unchanged.

| Gate | Test | Pass condition |
|---|---|---|
| Q0 | Step 2 short inference | known runtime/shards, libraries, 41/41, meaningful answer, process exit |
| Q1 | 32K, 4096 output, frozen partial-offload V2 F0 | actual retokenized prompt fits; complete valid V2 JSON, no silent truncation, resolver invoked |
| Q2 | 64K, 4096 output, frozen long-history V2 F0 | actual prompt >32K when available and fits 64K; real inference, correct library maps, peak memory, no OOM, output valid, resource release |
| Q3 | matched replay, Qwen3 vs Qwen4 | same frozen first-request V2 prompts; validation records and semantic scoring |
| Q4 | one live bounded feedback round | Qwen4-generated accepted anchor, expansion, new no-trace + diagnostic measurement; Basic comparison unchanged if run through compare-feedback |

If Q1 prompt does not fit 32K after Qwen4 tokenization, choose a smaller existing V2 snapshot or record a separately fitted smoke input. Do not silently trim the common matched prompt. If Q2 cannot fit 64K or cannot allocate, stop and report; do not silently reduce benchmark settings or change models. 128K qualification and thinking are optional separate experiments after Q0–Q4; they are not prerequisites to finish import.

## 5. Exact replay input and comparison

`reports/plan12c_final/replay_comparison.json` contains V2 `attempts[0].instruction`, `fitted_f0`, `prompt_sha256`, `completions`, and validation records. Use V2 first attempts for `partial-offload`, `retry`, `long-history`. Their original Qwen3 input counts were 25,447 / 26,457 / 47,814; count anew on Qwen4. Reconstruct prompt exactly as `instruction + '\n' + json.dumps(fitted_f0, ensure_ascii=False, separators=(',', ':'))`, verify `prompt_sha256`, and for completed production submissions use actual `submitted_instruction` and submitted payload hash. Verify no future-round or held-out data is introduced. The original `retry` snapshot is a replay input already containing prior-attempt context; label correctly. These cases are regression comparisons, not fresh held-out tests of model ability.

Extend `reports/plan12c_final/replay.py` or extract its existing validation loop for reuse by a new 12d script. Keep original reports immutable. First compare one actual V2 request per snapshot for each model using identical prompt bytes and output cap 4096, 64K context, original guide/schema, matched sampling controls and cache disabled. Use existing Qwen3 archived responses only if actual submitted prompt hash and settings match (otherwise rerun Qwen3 on exact input). Follow-up retries naturally differ by model; report them separately and match retry ceilings, do not claim subsequent prompt equality. Preserve first-attempt and retry-inclusive counts separately. Do not modify prompts between models to make one look better. The two runtime versions differ; report as a deployment comparison, not pure model causal isolation.

Evaluate legal/novel proposals, evidence IDs and parent scope, interpretation accuracy, plausible mechanism, unsupported claims, output completeness, decision time and measured memory domain/peak. Reuse previous rubric with human/independent review, not model self-score. No arbitrary requirement that Qwen4 beat Qwen3. Choose based on evidence, or retain Qwen3 if Qwen4 is not reliable enough. Save an explicit recommendation, not auto-switch formal experiment.

## 6. Live feedback and verification

After Q0–Q3 pass, resolve the new smoke config. Existing command from 12c-Final reproduce script:

```bash
export PATH=/opt/venvs/rocm10-venv/bin:$PATH # existing benchmark environment
# Use an unused experiment ID. The Qwen4 child overrides its environment only.
timeout --signal=INT --kill-after=30s 60m .venv/bin/bench compare-feedback configs/experiments/feedback_12d_qwen4_smoke.yaml
```

Inspect `compare-feedback` CLI and resolved config first; preserve existing shared Round 0 and one feedback round per policy with <=9 measured followups each. Do not rerun full formal matrix. Record Qwen4 direct anchors separately from expansion/fallback; if no Qwen4 anchor is accepted, integration gate Q4 is not demonstrated even if expansion filled a batch. Record actual `advisor_rounds/01.json`, raw response, submitted hashes, resolver results, candidate IDs and corresponding new hardware receipts. Reuse existing `verify_live.py` logic parameterized for new experiment; do not overwrite prior verifier output. Generate existing dashboard using `bench observatory` and verify model identity and full actual LLM conclusions. Run full applicable regression tests (`.venv/bin/python -m pytest -q tests`) and `git diff --check`; preserve existing tests, add only targeted new ones for launch isolation, all-shard rejection, context and cleanup.

## 7. Mandatory evidence and stop policy

Output to `reports/plan12d_qwen4/` (or fresh versioned sibling): `preflight.log`, `artifact_manifest.json`, `standalone/` logs + response + maps, `effective_config_diff.json`, `launch_receipts.json`, `qualification.json`, `matched_replay.json`, `matched_replay.md`, `live_verifier.log`, `tests.log`, `recommendation.md`, `reproduce.sh`. Reference actual archived experiment paths; no duplicate raw dumps unnecessarily. Record startup/prefill/generation and end-to-end Advisor time separately where available, memory domain and sampling limits, no-cache proof, actual config, runtime hash, library maps and process exit. Keep old Qwen3 experiment and replay archives intact.

Hard gates: (1) expected files and all hashes; (2) Qwen4 libraries and 41/41 offload; (3) true V2 JSON with real F0 at 32K/64K; (4) matched replay results and limitations; (5) one real accepted Qwen4 proposal and downstream hardware measurement; (6) unchanged benchmark environment, complete resource release and regression. Use a two-hour initial qualification budget; if an environment blocker cannot be resolved with existing artifacts, report BLOCKED and retain Qwen3 instead of rebuilding LLVM/ROCm or changing Research files. A successful generic chat or historical replay alone is not completion. Optional long-context/thinking followup only after mandatory gates. Model adoption is a separate decision based on the report. Do not clean old dumps until replay dependencies have been protected; storage cleanup is a separate workstream. General repository cleanup is after Feature Freeze.
