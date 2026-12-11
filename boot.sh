#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
bench="$PWD/.venv/bin/bench"
config="configs/experiments/feedback_10_weighted_regression.yaml"

case "${1:-}" in
    --test)
        shift
        ;;
    --formal)
        config="configs/experiments/feedback_12d_formal_105_extended.yaml"
        shift
        ;;
    --formal-105-two-rounds)
        config="configs/experiments/feedback_12d_formal_105.yaml"
        shift
        ;;
    --formal-default-dataset)
        config="configs/experiments/feedback_12d_formal_default_dataset.yaml"
        shift
        ;;
    --formal-5-seeds)
        config="configs/experiments/feedback_12d_final_formal_5seeds.yaml"
        shift
        ;;
    --formal-weighted)
        config="configs/experiments/feedback_10_weighted.yaml"
        shift
        ;;
    --formal-stage10)
        config="configs/experiments/feedback_10_formal.yaml"
        shift
        ;;
    --formal-09a)
        config="configs/experiments/feedback_09a_formal.yaml"
        shift
        ;;
    --test-09a)
        config="configs/experiments/feedback_09a_regression.yaml"
        shift
        ;;
    --phase1)
        config="configs/experiments/feedback_09a.yaml"
        shift
        ;;
esac

if [[ ! -x "$bench" ]]; then
    printf 'Project CLI is missing. Install it with .venv/bin/python -m pip install -e .\n' >&2
    exit 1
fi

if ! command -v amd-smi >/dev/null || ! command -v rocprofv3 >/dev/null; then
    rocm_venv="${F8_ROCM_VENV:-/opt/venvs/rocm10-venv}"
    export PATH="$rocm_venv/bin:$PATH"
fi

if [[ "${1:-}" == "--probe-only" ]]; then
    exec "$bench" probe --config "$config"
fi

if [[ "${1:-}" == "--report-only" ]]; then
    exec "$bench" compare-feedback "$config" "$@"
fi

"$bench" probe --config "$config"
exec "$bench" compare-feedback "$config" "$@"
