# Deterministic Configuration Impact Report

Validated 287 historical and 40/43 12c LLM/Basic input pairs. Kept 370 unique measured pairs.
Pooled smoke views count common measurements once and retain independent branch runs. Deltas are canonical target minus baseline. Measurement signatures and partitions remain separate. Quality deltas are percentage points.

| Axis | Historical pairs | 12c smoke pairs |
|---|---:|---:|
| quantization | 77 | 31 |
| decoding | 90 | 30 |
| kv_cache_precision | 51 | 20 |
| threads | 35 | Insufficient |
| batch_size | 24 | 2 |
| ubatch_size | 7 | Insufficient |
| gpu_layers | 3 | Insufficient |
| flash_attention | Insufficient | Insufficient |

| Cohort | Axis | Transition | Metric | n | Median delta | Min to max |
|---|---|---|---|---:|---:|---:|
| 12c_smoke | batch_size | 512 → 1024 | decode_tps (tokens/s) | 2 | +0.4858 | +0.2682 to +0.7033 |
| 12c_smoke | batch_size | 512 → 1024 | overall_pass_rate (pp) | 2 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | batch_size | 512 → 1024 | package_j_per_100_tokens (J/100 tokens) | 2 | -3.7492 | -6.2550 to -1.2435 |
| 12c_smoke | batch_size | 512 → 1024 | tpot_ms (ms/token) | 2 | -0.0340 | -0.0493 to -0.0187 |
| 12c_smoke | batch_size | 512 → 1024 | ttft_ms (ms) | 2 | +0.8951 | +0.6184 to +1.1717 |
| 12c_smoke | decoding | ngram_simple → draft_simple | decode_tps (tokens/s) | 10 | +24.4688 | -16.7769 to +39.3484 |
| 12c_smoke | decoding | ngram_simple → draft_simple | overall_pass_rate (pp) | 10 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | decoding | ngram_simple → draft_simple | package_j_per_100_tokens (J/100 tokens) | 10 | -23.1457 | -34.4852 to +3.6138 |
| 12c_smoke | decoding | ngram_simple → draft_simple | tpot_ms (ms/token) | 10 | -2.0170 | -4.4993 to +0.9349 |
| 12c_smoke | decoding | ngram_simple → draft_simple | ttft_ms (ms) | 10 | +51.7065 | +44.4633 to +57.7204 |
| 12c_smoke | decoding | standard → draft_simple | decode_tps (tokens/s) | 9 | +4.7658 | -24.5199 to +28.9275 |
| 12c_smoke | decoding | standard → draft_simple | overall_pass_rate (pp) | 9 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | decoding | standard → draft_simple | package_j_per_100_tokens (J/100 tokens) | 9 | +1.2815 | -13.7271 to +13.1626 |
| 12c_smoke | decoding | standard → draft_simple | tpot_ms (ms/token) | 9 | -0.3313 | -2.9083 to +1.2982 |
| 12c_smoke | decoding | standard → draft_simple | ttft_ms (ms) | 9 | +50.3151 | +45.8510 to +55.9398 |
| 12c_smoke | decoding | standard → ngram_simple | decode_tps (tokens/s) | 11 | -10.4209 | -20.2067 to -5.0654 |
| 12c_smoke | decoding | standard → ngram_simple | overall_pass_rate (pp) | 11 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | decoding | standard → ngram_simple | package_j_per_100_tokens (J/100 tokens) | 11 | +19.8924 | +6.4705 to +27.5404 |
| 12c_smoke | decoding | standard → ngram_simple | tpot_ms (ms/token) | 11 | +1.4490 | +0.2515 to +1.7649 |
| 12c_smoke | decoding | standard → ngram_simple | ttft_ms (ms) | 11 | -0.4408 | -1.7515 to +2.5991 |
| 12c_smoke | kv_cache_precision | f16 → q4_0 | decode_tps (tokens/s) | 3 | -4.0651 | -5.3474 to -3.9944 |
| 12c_smoke | kv_cache_precision | f16 → q4_0 | overall_pass_rate (pp) | 3 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | kv_cache_precision | f16 → q4_0 | package_j_per_100_tokens (J/100 tokens) | 3 | +4.1381 | +3.4714 to +4.3901 |
| 12c_smoke | kv_cache_precision | f16 → q4_0 | tpot_ms (ms/token) | 3 | +0.3899 | +0.2878 to +0.5575 |
| 12c_smoke | kv_cache_precision | f16 → q4_0 | ttft_ms (ms) | 3 | +4.9803 | +4.3057 to +6.0282 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | decode_tps (tokens/s) | 15 | -2.2379 | -6.6696 to -0.0568 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | native_draft_acceptance_rate (fraction) | 6 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | overall_pass_rate (pp) | 15 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | package_j_per_100_tokens (J/100 tokens) | 15 | +1.4007 | -2.0370 to +5.6895 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | tpot_ms (ms/token) | 15 | +0.1729 | +0.0043 to +0.3955 |
| 12c_smoke | kv_cache_precision | f16 → q8_0 | ttft_ms (ms) | 15 | +4.8975 | -0.7272 to +10.4529 |
| 12c_smoke | kv_cache_precision | q8_0 → q4_0 | decode_tps (tokens/s) | 2 | -0.9762 | -3.1094 to +1.1570 |
| 12c_smoke | kv_cache_precision | q8_0 → q4_0 | overall_pass_rate (pp) | 2 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | kv_cache_precision | q8_0 → q4_0 | package_j_per_100_tokens (J/100 tokens) | 2 | -0.8035 | -0.8167 to -0.7902 |
| 12c_smoke | kv_cache_precision | q8_0 → q4_0 | tpot_ms (ms/token) | 2 | +0.0720 | -0.0871 to +0.2310 |
| 12c_smoke | kv_cache_precision | q8_0 → q4_0 | ttft_ms (ms) | 2 | +0.2517 | -0.6226 to +1.1260 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | decode_tps (tokens/s) | 10 | +31.4762 | +1.0639 to +42.0301 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | native_draft_acceptance_rate (fraction) | 2 | -0.0146 | -0.0146 to -0.0146 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | native_draft_acceptance_rate (fraction) | 4 | +0.2194 | +0.2194 to +0.2194 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | overall_pass_rate (pp) | 10 | -25.0000 | -25.0000 to -25.0000 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | package_j_per_100_tokens (J/100 tokens) | 10 | -9.6613 | -22.3136 to +6.3708 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | tpot_ms (ms/token) | 10 | -1.8086 | -3.0964 to -0.0688 |
| 12c_smoke | quantization | Q4_K_M → IQ2_XS | ttft_ms (ms) | 10 | +3.5209 | +0.1856 to +6.2312 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | decode_tps (tokens/s) | 9 | +61.6190 | +8.6720 to +65.0186 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | native_draft_acceptance_rate (fraction) | 2 | -0.0146 | -0.0146 to -0.0146 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | native_draft_acceptance_rate (fraction) | 4 | +0.2194 | +0.2194 to +0.2194 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | overall_pass_rate (pp) | 9 | -25.0000 | -25.0000 to -25.0000 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | package_j_per_100_tokens (J/100 tokens) | 9 | -26.1540 | -41.3175 to -0.6174 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | tpot_ms (ms/token) | 9 | -4.8610 | -6.0035 to -0.5974 |
| 12c_smoke | quantization | Q8_0 → IQ2_XS | ttft_ms (ms) | 9 | +1.9620 | -0.5913 to +9.0494 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | decode_tps (tokens/s) | 12 | +22.1283 | +6.2703 to +32.9506 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | overall_pass_rate (pp) | 12 | +0.0000 | +0.0000 to +0.0000 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | package_j_per_100_tokens (J/100 tokens) | 12 | -13.2402 | -21.9355 to -1.7238 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | tpot_ms (ms/token) | 12 | -2.9080 | -3.3587 to -0.4592 |
| 12c_smoke | quantization | Q8_0 → Q4_K_M | ttft_ms (ms) | 12 | -1.0984 | -5.9986 to +4.9245 |
| historical_formal | batch_size | 256 → 1024 | decode_tps (tokens/s) | 19 | +0.0375 | -0.6186 to +0.7236 |
| historical_formal | batch_size | 256 → 1024 | native_draft_acceptance_rate (fraction) | 6 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 256 → 1024 | native_draft_acceptance_rate (fraction) | 7 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 256 → 1024 | overall_pass_rate (pp) | 19 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 256 → 1024 | package_j_per_100_tokens (J/100 tokens) | 19 | -0.2943 | -3.1201 to +6.4351 |
| historical_formal | batch_size | 256 → 1024 | tpot_ms (ms/token) | 19 | -0.0039 | -0.0490 to +0.0296 |
| historical_formal | batch_size | 256 → 1024 | ttft_ms (ms) | 19 | +0.4793 | -2.0162 to +14.9624 |
| historical_formal | batch_size | 256 → 512 | decode_tps (tokens/s) | 2 | -0.0615 | -0.0915 to -0.0314 |
| historical_formal | batch_size | 256 → 512 | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 256 → 512 | overall_pass_rate (pp) | 2 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 256 → 512 | package_j_per_100_tokens (J/100 tokens) | 2 | +1.5715 | +0.3680 to +2.7750 |
| historical_formal | batch_size | 256 → 512 | tpot_ms (ms/token) | 2 | +0.0045 | +0.0024 to +0.0065 |
| historical_formal | batch_size | 256 → 512 | ttft_ms (ms) | 2 | +7.4687 | -0.0529 to +14.9902 |
| historical_formal | batch_size | 512 → 1024 | decode_tps (tokens/s) | 3 | +0.1344 | +0.1332 to +0.7390 |
| historical_formal | batch_size | 512 → 1024 | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 512 → 1024 | overall_pass_rate (pp) | 3 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | batch_size | 512 → 1024 | package_j_per_100_tokens (J/100 tokens) | 3 | -2.9234 | -5.0006 to -0.5308 |
| historical_formal | batch_size | 512 → 1024 | tpot_ms (ms/token) | 3 | -0.0101 | -0.0523 to -0.0096 |
| historical_formal | batch_size | 512 → 1024 | ttft_ms (ms) | 3 | -0.7546 | -7.3581 to -0.0278 |
| historical_formal | decoding | ngram_simple → draft_simple | decode_tps (tokens/s) | 29 | +24.5951 | -17.0662 to +39.5181 |
| historical_formal | decoding | ngram_simple → draft_simple | overall_pass_rate (pp) | 29 | +2.5641 | -2.5641 to +5.1282 |
| historical_formal | decoding | ngram_simple → draft_simple | package_j_per_100_tokens (J/100 tokens) | 29 | -27.9061 | -40.6174 to +3.7345 |
| historical_formal | decoding | ngram_simple → draft_simple | tpot_ms (ms/token) | 29 | -2.0764 | -4.5896 to +0.9586 |
| historical_formal | decoding | ngram_simple → draft_simple | ttft_ms (ms) | 29 | +48.7359 | +34.9866 to +57.4029 |
| historical_formal | decoding | standard → draft_simple | decode_tps (tokens/s) | 30 | +5.2146 | -26.2311 to +30.3357 |
| historical_formal | decoding | standard → draft_simple | overall_pass_rate (pp) | 30 | +1.2821 | -5.1282 to +5.1282 |
| historical_formal | decoding | standard → draft_simple | package_j_per_100_tokens (J/100 tokens) | 30 | -0.3081 | -25.3555 to +13.3754 |
| historical_formal | decoding | standard → draft_simple | tpot_ms (ms/token) | 30 | -0.3691 | -3.1393 to +1.3842 |
| historical_formal | decoding | standard → draft_simple | ttft_ms (ms) | 30 | +47.4487 | +33.7864 to +60.8234 |
| historical_formal | decoding | standard → ngram_simple | decode_tps (tokens/s) | 31 | -10.3790 | -20.9697 to -8.5992 |
| historical_formal | decoding | standard → ngram_simple | overall_pass_rate (pp) | 31 | +0.0000 | -5.1282 to +2.5641 |
| historical_formal | decoding | standard → ngram_simple | package_j_per_100_tokens (J/100 tokens) | 31 | +22.8542 | +7.4512 to +43.1056 |
| historical_formal | decoding | standard → ngram_simple | tpot_ms (ms/token) | 31 | +1.5775 | +0.4162 to +4.1462 |
| historical_formal | decoding | standard → ngram_simple | ttft_ms (ms) | 31 | -0.5415 | -3.5367 to +10.3901 |
| historical_formal | gpu_layers | 12 → all | decode_tps (tokens/s) | 3 | +72.7652 | +47.2199 to +81.6307 |
| historical_formal | gpu_layers | 12 → all | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | gpu_layers | 12 → all | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | gpu_layers | 12 → all | overall_pass_rate (pp) | 3 | +0.0000 | -2.5641 to +0.0000 |
| historical_formal | gpu_layers | 12 → all | package_j_per_100_tokens (J/100 tokens) | 3 | -47.6281 | -81.3776 to -41.7523 |
| historical_formal | gpu_layers | 12 → all | tpot_ms (ms/token) | 3 | -6.1363 | -9.7950 to -4.8092 |
| historical_formal | gpu_layers | 12 → all | ttft_ms (ms) | 3 | -40.2683 | -43.7191 to -34.1467 |
| historical_formal | kv_cache_precision | f16 → q4_0 | decode_tps (tokens/s) | 8 | -1.0739 | -7.0685 to -0.0776 |
| historical_formal | kv_cache_precision | f16 → q4_0 | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | kv_cache_precision | f16 → q4_0 | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | kv_cache_precision | f16 → q4_0 | overall_pass_rate (pp) | 8 | -3.8462 | -7.6923 to +7.6923 |
| historical_formal | kv_cache_precision | f16 → q4_0 | package_j_per_100_tokens (J/100 tokens) | 8 | -0.0216 | -1.7367 to +2.2232 |
| historical_formal | kv_cache_precision | f16 → q4_0 | tpot_ms (ms/token) | 8 | +0.1585 | +0.0059 to +0.3443 |
| historical_formal | kv_cache_precision | f16 → q4_0 | ttft_ms (ms) | 8 | +1.3361 | -2.5942 to +5.2760 |
| historical_formal | kv_cache_precision | f16 → q8_0 | decode_tps (tokens/s) | 36 | -1.2632 | -3.3067 to +2.7846 |
| historical_formal | kv_cache_precision | f16 → q8_0 | native_draft_acceptance_rate (fraction) | 11 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | kv_cache_precision | f16 → q8_0 | native_draft_acceptance_rate (fraction) | 11 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | kv_cache_precision | f16 → q8_0 | overall_pass_rate (pp) | 36 | -2.5641 | -5.1282 to +5.1282 |
| historical_formal | kv_cache_precision | f16 → q8_0 | package_j_per_100_tokens (J/100 tokens) | 36 | +1.3109 | -3.5405 to +16.4291 |
| historical_formal | kv_cache_precision | f16 → q8_0 | tpot_ms (ms/token) | 36 | +0.1452 | -0.7593 to +0.2673 |
| historical_formal | kv_cache_precision | f16 → q8_0 | ttft_ms (ms) | 36 | +0.5367 | -4.3140 to +16.2044 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | decode_tps (tokens/s) | 7 | -0.2030 | -4.0771 to +0.1936 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | overall_pass_rate (pp) | 7 | -5.1282 | -7.6923 to +2.5641 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | package_j_per_100_tokens (J/100 tokens) | 7 | +1.3668 | -2.5248 to +3.1472 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | tpot_ms (ms/token) | 7 | +0.0359 | -0.0147 to +0.1903 |
| historical_formal | kv_cache_precision | q8_0 → q4_0 | ttft_ms (ms) | 7 | +1.0208 | -1.0601 to +5.6387 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | decode_tps (tokens/s) | 23 | +32.1146 | +1.3369 to +42.6781 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | native_draft_acceptance_rate (fraction) | 6 | -0.0146 | -0.0146 to -0.0146 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | native_draft_acceptance_rate (fraction) | 8 | +0.2194 | +0.2194 to +0.2194 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | overall_pass_rate (pp) | 23 | -61.5385 | -66.6667 to -56.4103 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | package_j_per_100_tokens (J/100 tokens) | 23 | -11.5733 | -29.3286 to +1.3524 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | tpot_ms (ms/token) | 23 | -1.8605 | -3.1191 to -0.0892 |
| historical_formal | quantization | Q4_K_M → IQ2_XS | ttft_ms (ms) | 23 | +7.5991 | +2.5351 to +17.2478 |
| historical_formal | quantization | Q8_0 → IQ2_XS | decode_tps (tokens/s) | 22 | +62.9314 | +9.6631 to +65.6039 |
| historical_formal | quantization | Q8_0 → IQ2_XS | native_draft_acceptance_rate (fraction) | 6 | -0.0146 | -0.0146 to -0.0146 |
| historical_formal | quantization | Q8_0 → IQ2_XS | native_draft_acceptance_rate (fraction) | 7 | +0.2194 | +0.2194 to +0.2194 |
| historical_formal | quantization | Q8_0 → IQ2_XS | overall_pass_rate (pp) | 22 | -64.1026 | -66.6667 to -56.4103 |
| historical_formal | quantization | Q8_0 → IQ2_XS | package_j_per_100_tokens (J/100 tokens) | 22 | -28.1310 | -44.0677 to -2.0988 |
| historical_formal | quantization | Q8_0 → IQ2_XS | tpot_ms (ms/token) | 22 | -4.9320 | -6.0920 to -0.6918 |
| historical_formal | quantization | Q8_0 → IQ2_XS | ttft_ms (ms) | 22 | -6.0687 | -10.6518 to -2.1645 |
| historical_formal | quantization | Q8_0 → Q4_K_M | decode_tps (tokens/s) | 32 | +21.9168 | +6.7040 to +32.5060 |
| historical_formal | quantization | Q8_0 → Q4_K_M | native_draft_acceptance_rate (fraction) | 12 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | quantization | Q8_0 → Q4_K_M | native_draft_acceptance_rate (fraction) | 10 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | quantization | Q8_0 → Q4_K_M | overall_pass_rate (pp) | 32 | -3.8462 | -7.6923 to +0.0000 |
| historical_formal | quantization | Q8_0 → Q4_K_M | package_j_per_100_tokens (J/100 tokens) | 32 | -12.6083 | -29.4904 to +4.0478 |
| historical_formal | quantization | Q8_0 → Q4_K_M | tpot_ms (ms/token) | 32 | -2.9914 | -3.1418 to -0.4832 |
| historical_formal | quantization | Q8_0 → Q4_K_M | ttft_ms (ms) | 32 | -13.0614 | -24.2725 to +0.1026 |
| historical_formal | threads | 4 → 16 | decode_tps (tokens/s) | 1 | +0.1346 | +0.1346 to +0.1346 |
| historical_formal | threads | 4 → 16 | native_draft_acceptance_rate (fraction) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 4 → 16 | overall_pass_rate (pp) | 1 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 4 → 16 | package_j_per_100_tokens (J/100 tokens) | 1 | -2.4517 | -2.4517 to -2.4517 |
| historical_formal | threads | 4 → 16 | tpot_ms (ms/token) | 1 | -0.0102 | -0.0102 to -0.0102 |
| historical_formal | threads | 4 → 16 | ttft_ms (ms) | 1 | +1.8845 | +1.8845 to +1.8845 |
| historical_formal | threads | 4 → 8 | decode_tps (tokens/s) | 20 | +0.0095 | -0.9479 to +1.3970 |
| historical_formal | threads | 4 → 8 | native_draft_acceptance_rate (fraction) | 6 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 4 → 8 | native_draft_acceptance_rate (fraction) | 6 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 4 → 8 | overall_pass_rate (pp) | 20 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 4 → 8 | package_j_per_100_tokens (J/100 tokens) | 20 | +0.3427 | -4.9685 to +2.7792 |
| historical_formal | threads | 4 → 8 | tpot_ms (ms/token) | 20 | -0.0007 | -0.0698 to +0.0672 |
| historical_formal | threads | 4 → 8 | ttft_ms (ms) | 20 | +0.6219 | -0.6332 to +8.2129 |
| historical_formal | threads | 8 → 16 | decode_tps (tokens/s) | 14 | -0.0885 | -0.6470 to +0.7138 |
| historical_formal | threads | 8 → 16 | native_draft_acceptance_rate (fraction) | 6 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 8 → 16 | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 8 → 16 | overall_pass_rate (pp) | 14 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | threads | 8 → 16 | package_j_per_100_tokens (J/100 tokens) | 14 | -1.5409 | -12.9404 to +2.9873 |
| historical_formal | threads | 8 → 16 | tpot_ms (ms/token) | 14 | +0.0066 | -0.0526 to +0.0481 |
| historical_formal | threads | 8 → 16 | ttft_ms (ms) | 14 | +1.0875 | -5.1666 to +10.8377 |
| historical_formal | ubatch_size | 128 → 256 | decode_tps (tokens/s) | 7 | -0.4931 | -1.1145 to +0.0149 |
| historical_formal | ubatch_size | 128 → 256 | native_draft_acceptance_rate (fraction) | 2 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | ubatch_size | 128 → 256 | native_draft_acceptance_rate (fraction) | 4 | +0.0000 | +0.0000 to +0.0000 |
| historical_formal | ubatch_size | 128 → 256 | overall_pass_rate (pp) | 7 | +0.0000 | -2.5641 to +2.5641 |
| historical_formal | ubatch_size | 128 → 256 | package_j_per_100_tokens (J/100 tokens) | 7 | +0.3873 | -2.1013 to +2.0044 |
| historical_formal | ubatch_size | 128 → 256 | tpot_ms (ms/token) | 7 | +0.0245 | -0.0020 to +0.0992 |
| historical_formal | ubatch_size | 128 → 256 | ttft_ms (ms) | 7 | -34.3547 | -51.6121 to -29.1135 |

## Quality, speed and energy trade-offs

- **historical_formal**, Q8_0 → Q4_K_M. Median changes were overall_pass_rate -3.8462 pp across 32 comparable pairs, package_j_per_100_tokens -12.6083 J/100 tokens across 32 comparable pairs, tpot_ms -2.9914 ms/token across 32 comparable pairs.
- **12c_smoke**, Q8_0 → Q4_K_M. Median changes were overall_pass_rate +0.0000 pp across 12 comparable pairs, package_j_per_100_tokens -13.2402 J/100 tokens across 12 comparable pairs, tpot_ms -2.9080 ms/token across 12 comparable pairs.

A negative TPOT or energy delta can accompany a quality loss. Read the corresponding quality row for the same transition. These are descriptive paired effects. Shared endpoints are not independent samples, and one repeat has no variability estimate. Missing measurements have no delta. Native speculative acceptance compares per-request median accepted/drafted ratios only within the same speculative mode with matched sample IDs and prompt/output lengths. Standard has no draft acceptance denominator. GPU phase effects are unavailable without calibrated boundaries.

[Pair endpoints and measurement references](configuration_impact_evidence.json) · [Aggregate CSV](configuration_impact_evidence.csv)
