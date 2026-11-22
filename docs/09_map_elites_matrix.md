# 09 · Fixed-environment search matrix

This experiment searches on one AMD ROCm device with llama.cpp and the pinned
Qwen3.5-2B target model. The target context capacity is 32,768 tokens. Each
workload fixes its actual input length. The output cap is 256 tokens, with
earlier EOS allowed. The initial run uses the 512-token workload.
The Advisor uses the existing local Qwen3-30B-A3B artifact. The draft is
Qwen3.5-0.8B Q4_K_M. [Pinned draft model](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/blob/c61c105fd9f6919021a9f13e7d98f11edfddc41e/Qwen3.5-0.8B-Q4_K_M.gguf)

| Dimension | Values | Count |
|---|---|---:|
| Threads | 4, 8, 16 | 3 |
| Batch | 256, 512, 1024 | 3 |
| Ubatch | 128, 256, 512 | 3 |
| GPU offload | 12 layers, all layers | 2 |
| Flash Attention | On, off | 2 |
| **M · Execution configurations** | | **108** |
| Target quantization | Q8_0, Q4_K_M, IQ2_XS | 3 |
| Decoding | Standard, native n-gram, native draft-model | 3 |
| Target KV cache | f16, q8_0, q4_0 for both K and V | 3 |
| Context capacity | 32,768 | 1 |
| **N · Model and decoding configurations** | | **27** |

The theoretical matrix has **2,916** configurations per workload. The
`ubatch_size <= batch_size` filter leaves **2,592**. The runtime's requirement
for Flash Attention with quantized V cache further reduces that number.
The installed ROCm build currently reports **1,728** candidates after both
filters. Other capability checks can reduce the available space further.

## Round 0 and feedback rounds

The archive uses nine niches defined by target quantization × decoding strategy.
Round 0 samples nine legal configurations with a fixed seed. It favors
boundary values for the ordered execution and KV axes and uses the seed to
break ties. If a niche has no legal candidate, an available niche supplies
the remaining slot. The selected candidate IDs are pinned in
`round0_selection.json` for resume.

Each later round asks the Advisor to select two legal, untested anchors.
MAP-Elites keeps the best measured configuration in each niche using the same
quality constraints and objectives as the recommender. Expansion starts with
those two anchors, then fills a batch of up to nine by selecting nearby
untested candidates across the niches. Earlier measurements stay in the
archive. When fewer than nine legal modes remain, the round only measures
the remaining modes.

The experiment uses two warmups and five untraced repetitions for speed,
a separate development quality pass, and three separate diagnostic repetitions.
All decoding modes use the same llama-server timing protocol. Finalists are
confirmed with fresh untraced repetitions and the held-out workload.

[Development checklist](<next 开发.md>)
