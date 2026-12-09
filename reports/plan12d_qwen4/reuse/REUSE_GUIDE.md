# 在另一个项目中使用 Qwen4-35B-A3B

同一台机器上，优先直接调用现有的 `llama-server`，让另一项目连它的 OpenAI 兼容接口。这样两个项目可以各自保留原有的 llama.cpp 版本，并共享已有的三个 GGUF 分片。当前已验证的是 Linux x86-64、AMD gfx1151、ROCm 10.2 上的文本推理。

## 1. 同机启动

检查 GPU 是否空闲。示例绑定回环地址，使用独立端口。正式共享使用时，两个项目可以连接同一个常驻 server，避免重复载入权重。

```bash
bin=/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin
venv=/opt/venvs/rocm102-venv
model_dir=/data/models/Qwen4-35B-A3B-GGUF
model="$model_dir/Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf"
port=18886

"$venv/bin/amd-smi" process
ss -Hln "sport = :$port"
ls -lh "$model_dir"/Qwen4-35B-A3B-Q4_K_M-*.gguf

env -u LD_LIBRARY_PATH GGML_CUDA_DISABLE_GRAPHS=1 "$bin/llama-server" \
  --host 127.0.0.1 --port "$port" --alias qwen4-35b-a3b \
  -m "$model" -ngl 99 -np 1 -c 32768 -b 2048 -ub 512 \
  --cache-prompt --reasoning-budget 0 --no-mmproj --fit off --spec-type none
```

传给 `-m` 的是第一个分片。其余两个分片须保持原文件名并放在同一目录。首轮 smoke 可改用 `-c 2048 --no-cache-prompt`，替换相应的 32K 和缓存参数。32K 是已验证的配置容量，原 smoke 使用短提示。实际会话需为输出预留上下文。

## 2. 在另一项目中接入

将 OpenAI 兼容客户端的 base URL 设为 `http://127.0.0.1:18886/v1`，model 设为 `qwen4-35b-a3b`。示例中的本机 server 无 API key。如果客户端要求填写，可使用仅用于本地配置的占位字符串。

```bash
curl -fsS http://127.0.0.1:18886/health
curl -fsS http://127.0.0.1:18886/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen4-35b-a3b","messages":[{"role":"user","content":"Name the capital of France in one short sentence."}],"temperature":0,"max_tokens":32,"cache_prompt":false}'
```

多轮调用由客户端发送完整的 `messages` 历史。工具调用通过 `tools` 传入 schema，从响应的 `message.tool_calls` 读取调用，执行工具后用匹配的 `tool_call_id` 回传。已有资格验证覆盖了结构化工具调用和两项多轮 Agent 会话。需要观察缓存时，可看响应的 `usage.prompt_tokens_details.cached_tokens`。

## 3. 需要独立存放时

这个构建是动态链接的。复制整个 `build/bin` 目录并保留符号链接；这里的 `llama-server` 本身只有约 31 KiB，主要实现位于共享库。二进制的 ELF RUNPATH 含原构建绝对路径，所以从复制目录运行时，必须明确指向副本的库目录。下面的 `target` 可替换成另一项目的路径。

```bash
source=/data/cf/research/qualification/qwen4-runtime-fix-20261208/build/bin
target="$PWD/vendor/qwen4-runtime/bin"
venv=/opt/venvs/rocm102-venv
sdk=$("$venv/bin/python" -c 'import sysconfig; print(sysconfig.get_path("purelib") + "/_rocm_sdk_devel")')

mkdir -p "$target"
cp -a "$source"/. "$target"/
runtime_libs="$target:$sdk/lib"
env LD_LIBRARY_PATH="$runtime_libs" ldd "$target/llama-server"
env LD_LIBRARY_PATH="$runtime_libs" "$target/llama-server" --version
```

检查 `ldd` 中的 `libllama*`、`libggml*` 和 `libmtmd*` 都解析到副本目录，且没有 `not found`。实际启动时将第 1 节的 `env -u LD_LIBRARY_PATH` 改成 `env LD_LIBRARY_PATH="$runtime_libs"`，并把 `bin` 指到副本目录。首次验证启动时加 `--log-verbose`，从日志确认 `offloaded 41/41 layers to GPU`，再用实际 server PID 核验库映射。

```bash
pid=12345  # 替换为实际的服务进程 PID
awk '/libamdhip64|libhsa-runtime64|libggml-hip/ {print $NF}' "/proc/$pid/maps" | sort -u
```

HIP 和 HSA 库应来自 `/opt/venvs/rocm102-venv/`。从另一项目的环境启动时尤其要检查这一点。

## 4. 换机器时

这套产物针对 gfx1151，依赖目标主机的 GPU 驱动、ROCm 10.2 和兼容的 Linux 用户态库。相同主机环境可以尝试按第 3 节部署后重新 smoke。GPU 架构、驱动或系统 ABI 不同，按目标机器重建。源码 pin 为 `d9fdc03b8f4b7848a272fe196297f2e7c38ff630`，构建参数见同包的 `qualify-runtime.sh` 的 `build` 分支。模型 revision 为 `a13293c9b6e09d4a3d767b3f5cad8e0b8491eb11`，随包 manifest 可核验每片 SHA-256。

32K smoke 的 ROCm 模型缓冲为 19,861.46 MiB，同时记录了约 11,501 MiB 的 Host 模型分配。这些是引擎分配记录，实际 UMA 预算还需考虑上下文和其他活动进程。旧项目如果报 `unknown pre-tokenizer type: qwen4`，先检查调用的二进制是否仍指向旧构建。保留 GGUF 原始 tokenizer 元数据。
