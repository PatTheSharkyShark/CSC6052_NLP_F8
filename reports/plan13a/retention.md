# Plan 13A retention and restoration

## Executable dependencies

- Archived comparison replay consumes the resolved experiment YAML, Round 0 snapshot, run manifests and benchmark results, normalized analysis and trace summaries, candidate lineage and decision records. Keep these files online, along with quality observations, Advisor F0 and responses, and all reproducibility and provenance files.
- Configuration impact analysis consumes the comparison and snapshot plus archived evaluation, feedback, decision records and run manifest links. Keep saved impact evidence and Advisor interpretations online.
- Dashboard regeneration uses those same compact inputs and request outputs for scores and decisions. GPU timeline windows additionally read native ROCprof CSVs. Restore the native files for the requested run before exporting or verifying exact dispatch windows. Existing rendered dashboard files remain online.
- Full Round 0 evidence verification and resuming shared-seed branches read and hash the raw paths declared by the snapshot. Restore listed cold members of all relevant branch copies first. The manifest records the snapshot checksum wherever applicable. Restore native SQLite databases for independent ROCprof analysis.
- The documentation references and YAML experiment identifiers from the accepted inventory identify historical runs. The Plan 12 replay and evidence scripts are executable readers for weighted history and additionally require the raw inputs described above. Existing snapshot references are kept intact.

## Exact proposed relocation

Only numeric ROCprof database and CSV outputs in the three target trees are candidates. All other data stays in place, including Plan 12c, 12c-Final, Qwen4 and current formal artifacts. The cold archive uses individual zstd members under the git-ignored `results/.cold/plan13a/` on the current filesystem. This is a compressed local copy.

`candidates.json` is the preflight path inventory. `pilot.json` records real round-trip results from median-size CSV and database files in each experiment. After every member is byte-verified, `relocation-for-approval.json` records the exact original and cold paths, sizes, checksums, known dependencies and per-file restoration commands. `verified-summary.json` reports the measured space impact. Restoration acquires the hardware lock, decompresses into a temporary file beside the original path, verifies SHA-256, restores the recorded mode and modification time, and atomically renames the file into place. An existing destination causes the command to fail without overwriting it. The pilot exercises this same restore path in scratch space.

Originals remain online until explicit approval. A missing final manifest or nonzero exit code means the relocation list is unverified and cannot be approved as complete.
