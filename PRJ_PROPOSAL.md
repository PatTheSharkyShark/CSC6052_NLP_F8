F8An on-device benchmark: measure, then improve, a small model on a phone or laptop
📏 build a benchmark🧰 reusable tool🔥 2026 hot topic🌱 easy starton-devicephone / laptop / NPUno GPU needed

Gemma 4 E2B (2.3B effective, audio and vision input, Apache-2.0) runs on an iPhone 17 Pro at roughly 40 tokens per second with MLX; Qwen3-0.6B/1.7B, SmolLM3 and Liquid's LFM2.5 are the other usual suspects. The research question is a protocol, not a demo: on your device, which runtime, quantization, context length and speculative-decoding setting meets a stated latency target, and what does each setting cost in accuracy and battery? A fixed task set (50 prompts: QA, summarisation, a tool call, one image) and a fixed measurement script make the numbers comparable across teams.
Compare
runtimes (llama.cpp, MLC-LLM, ExecuTorch, MNN-LLM, MLX, Android AICore) · quantization levels (Q8, Q4, 2-bit) · with and without speculative or n-gram drafting, on the same model and prompts.
Measure
time to first token, decode tokens per second, peak memory, energy per 100 tokens (battery API or a USB power meter), accuracy on the task set, thermal throttling over a 10-minute run.
Deliver
a measurement script anyone can run on their phone, the trade-off table, and a recommended configuration per latency target.
Week 1
task set, measurement script, one runtime
Week 2
other runtimes and quantizations
Week 3
speculative decoding, energy, throttling
Week 4
table, recommendation, write-up
Start from: llama.cpp · MLC-LLM · ExecuTorch · MNN-LLM · MLX · Gemma 4 in Android AICore · Gemma 4 E2B/E4B · posts on X: Gemma 4 on an iPhone at 40 tok/s, M5 Max community benchmarks vs. the "4×" claim, LFM2.5-2.6B, an agentic on-device model, the local LLM playbook (Raspberry Pi to RTX 5090) · mllm-NPU for NPU prefill.