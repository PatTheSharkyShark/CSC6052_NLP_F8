#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
out=reports/plan13a
trap 'rc=$?; printf "%s\n" "$rc" > "$out/exit-code.tmp"; mv "$out/exit-code.tmp" "$out/exit-code"' EXIT

printf '%s\n' waiting_for_formal > "$out/stage"
# Defer all bulk I/O until the formal worker exits, including its impact report.
timeout 36h bash -c '
    while systemctl --user is-active --quiet nlp-f8-formal-freeze.service; do
        sleep 60
    done
'
printf '%s\n' pilot_and_archive > "$out/stage"
flock -n results/.scheduler.lock nice -n 10 ionice -c 2 -n 7 \
    timeout --signal=INT --kill-after=60s 16h python3 "$out/storage.py" archive
printf '%s\n' verified_awaiting_approval > "$out/stage"
