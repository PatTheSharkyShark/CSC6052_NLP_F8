# Configuration impact report

Validated 287 measured single-axis pairs and 1,435 metric deltas.
Deltas are target minus baseline. Rates are fractions, TPOT uses ms/token, and energy uses J/100 tokens.
Pairs share the archived evaluation partition and matching metric signatures. Repeated configurations can occur in multiple pairs.
These descriptive differences do not establish independent effects or significance.
Flash Attention has no comparable pair. Uncalibrated GPU stage intersections are excluded.

| Axis | From | To | Metric | Pairs | Median delta | Range |
|---|---|---|---|---:|---:|---|
| batch_size | 256 | 1024 | overall_pass_rate | 19 | +0.0000 | +0.0000 to +0.0000 |
| batch_size | 256 | 1024 | package_j_per_100_tokens | 19 | -0.2943 | -3.1201 to +6.4351 |
| batch_size | 256 | 1024 | tpot_ms | 19 | -0.0039 | -0.0490 to +0.0296 |
| batch_size | 256 | 512 | overall_pass_rate | 2 | +0.0000 | +0.0000 to +0.0000 |
| batch_size | 256 | 512 | package_j_per_100_tokens | 2 | +1.5715 | +0.3680 to +2.7750 |
| batch_size | 256 | 512 | tpot_ms | 2 | +0.0045 | +0.0024 to +0.0065 |
| batch_size | 512 | 1024 | overall_pass_rate | 3 | +0.0000 | +0.0000 to +0.0000 |
| batch_size | 512 | 1024 | package_j_per_100_tokens | 3 | -2.9234 | -5.0006 to -0.5308 |
| batch_size | 512 | 1024 | tpot_ms | 3 | -0.0101 | -0.0523 to -0.0096 |
| decoding | ngram_simple | draft_simple | overall_pass_rate | 29 | +0.0256 | -0.0256 to +0.0513 |
| decoding | ngram_simple | draft_simple | package_j_per_100_tokens | 29 | -27.9061 | -40.6174 to +3.7345 |
| decoding | ngram_simple | draft_simple | tpot_ms | 29 | -2.0764 | -4.5896 to +0.9586 |
| decoding | standard | draft_simple | overall_pass_rate | 30 | +0.0128 | -0.0513 to +0.0513 |
| decoding | standard | draft_simple | package_j_per_100_tokens | 30 | -0.3081 | -25.3555 to +13.3754 |
| decoding | standard | draft_simple | tpot_ms | 30 | -0.3691 | -3.1393 to +1.3842 |
| decoding | standard | ngram_simple | overall_pass_rate | 31 | +0.0000 | -0.0513 to +0.0256 |
| decoding | standard | ngram_simple | package_j_per_100_tokens | 31 | +22.8542 | +7.4512 to +43.1056 |
| decoding | standard | ngram_simple | tpot_ms | 31 | +1.5775 | +0.4162 to +4.1462 |
| gpu_layers | 12 | all | overall_pass_rate | 3 | +0.0000 | -0.0256 to +0.0000 |
| gpu_layers | 12 | all | package_j_per_100_tokens | 3 | -47.6281 | -81.3776 to -41.7523 |
| gpu_layers | 12 | all | tpot_ms | 3 | -6.1363 | -9.7950 to -4.8092 |
| kv_cache_precision | f16 | q4_0 | overall_pass_rate | 8 | -0.0385 | -0.0769 to +0.0769 |
| kv_cache_precision | f16 | q4_0 | package_j_per_100_tokens | 8 | -0.0216 | -1.7367 to +2.2232 |
| kv_cache_precision | f16 | q4_0 | tpot_ms | 8 | +0.1585 | +0.0059 to +0.3443 |
| kv_cache_precision | f16 | q8_0 | overall_pass_rate | 36 | -0.0256 | -0.0513 to +0.0513 |
| kv_cache_precision | f16 | q8_0 | package_j_per_100_tokens | 36 | +1.3109 | -3.5405 to +16.4291 |
| kv_cache_precision | f16 | q8_0 | tpot_ms | 36 | +0.1452 | -0.7593 to +0.2673 |
| kv_cache_precision | q8_0 | q4_0 | overall_pass_rate | 7 | -0.0513 | -0.0769 to +0.0256 |
| kv_cache_precision | q8_0 | q4_0 | package_j_per_100_tokens | 7 | +1.3668 | -2.5248 to +3.1472 |
| kv_cache_precision | q8_0 | q4_0 | tpot_ms | 7 | +0.0359 | -0.0147 to +0.1903 |
| quantization | Q4_K_M | IQ2_XS | overall_pass_rate | 23 | -0.6154 | -0.6667 to -0.5641 |
| quantization | Q4_K_M | IQ2_XS | package_j_per_100_tokens | 23 | -11.5733 | -29.3286 to +1.3524 |
| quantization | Q4_K_M | IQ2_XS | tpot_ms | 23 | -1.8605 | -3.1191 to -0.0892 |
| quantization | Q8_0 | IQ2_XS | overall_pass_rate | 22 | -0.6410 | -0.6667 to -0.5641 |
| quantization | Q8_0 | IQ2_XS | package_j_per_100_tokens | 22 | -28.1310 | -44.0677 to -2.0988 |
| quantization | Q8_0 | IQ2_XS | tpot_ms | 22 | -4.9320 | -6.0920 to -0.6918 |
| quantization | Q8_0 | Q4_K_M | overall_pass_rate | 32 | -0.0385 | -0.0769 to +0.0000 |
| quantization | Q8_0 | Q4_K_M | package_j_per_100_tokens | 32 | -12.6083 | -29.4904 to +4.0478 |
| quantization | Q8_0 | Q4_K_M | tpot_ms | 32 | -2.9914 | -3.1418 to -0.4832 |
| threads | 4 | 16 | overall_pass_rate | 1 | +0.0000 | +0.0000 to +0.0000 |
| threads | 4 | 16 | package_j_per_100_tokens | 1 | -2.4517 | -2.4517 to -2.4517 |
| threads | 4 | 16 | tpot_ms | 1 | -0.0102 | -0.0102 to -0.0102 |
| threads | 4 | 8 | overall_pass_rate | 20 | +0.0000 | +0.0000 to +0.0000 |
| threads | 4 | 8 | package_j_per_100_tokens | 20 | +0.3427 | -4.9685 to +2.7792 |
| threads | 4 | 8 | tpot_ms | 20 | -0.0007 | -0.0698 to +0.0672 |
| threads | 8 | 16 | overall_pass_rate | 14 | +0.0000 | +0.0000 to +0.0000 |
| threads | 8 | 16 | package_j_per_100_tokens | 14 | -1.5409 | -12.9404 to +2.9873 |
| threads | 8 | 16 | tpot_ms | 14 | +0.0066 | -0.0526 to +0.0481 |
| ubatch_size | 128 | 256 | overall_pass_rate | 7 | +0.0000 | -0.0256 to +0.0256 |
| ubatch_size | 128 | 256 | package_j_per_100_tokens | 7 | +0.3873 | -2.1013 to +2.0044 |
| ubatch_size | 128 | 256 | tpot_ms | 7 | +0.0245 | -0.0020 to +0.0992 |

[Directional aggregate and pair IDs](configuration-impact.csv) · [Pair-level values and raw run IDs](../plan12_overnight_20261207/paired_comparison.csv) · [Source impact projection](../plan12_overnight_20261207/replay/configuration_impact.json)
