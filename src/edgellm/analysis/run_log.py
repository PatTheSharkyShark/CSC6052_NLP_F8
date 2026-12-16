import json
from dataclasses import dataclass
from pathlib import Path

from edgellm.core.planner import fingerprint


RUN_LOG_FILENAME = "run.log.md"
BACKEND_LABELS = {"cpu": "CPU", "rocm": "ROCm", "vulkan": "Vulkan"}
RUNTIME_LABELS = {"llama_cpp": "llama.cpp", "mock": "Mock"}
CONFIG_LABELS = {
    "runtime": "Runtime",
    "backend": "Backend",
    "quantization": "Quantization",
    "threads": "Threads",
    "batch_size": "Batch size",
    "ubatch_size": "Ubatch size",
    "flash_attention": "Flash Attention",
    "gpu_layers": "GPU layers",
    "kv_cache_precision": "KV cache",
    "context_capacity_tokens": "Context (tokens)",
    "max_output_tokens": "Max output (tokens)",
    "decoding": "Decoding",
}


@dataclass(frozen=True)
class RunMode:
    parameters: dict
    round_number: int
    metrics: dict
    status: str
    traces: int


def _label(key, value):
    if key == "backend":
        return BACKEND_LABELS.get(value, value)
    if key == "runtime":
        return RUNTIME_LABELS.get(value, value)
    if isinstance(value, bool):
        return "On" if value else "Off"
    return value


def _cell(value):
    return str(value).replace("|", r"\|").replace("\n", " ") if value is not None else "—"


def _row(label, values):
    return "| " + " | ".join(_cell(value) for value in (label, *values)) + " |"


def _mode_title(mode, baselines, axes):
    parameters = mode.parameters
    cell = (parameters.get("backend"), parameters.get("quantization"), parameters.get("decoding"))
    decoding = {"ngram_simple": "N-gram", "draft_simple": "Draft"}.get(cell[2])
    title = " / ".join(str(label) for label in (_label("backend", cell[0]), cell[1], decoding) if label) or "Default"
    if parameters.get("runtime") in {"mlx_lm", "transformers", "mistralrs"}:
        title = f"{parameters['runtime']} / {title}"
    baseline = baselines.get((*cell, parameters.get("runtime")), {})
    changes = ", ".join(
        f"{CONFIG_LABELS.get(key, key)} {_label(key, parameters[key])}"
        for key in axes if key in parameters and parameters[key] != baseline.get(key)
    )
    return f"{title}<br>{changes}" if changes else title


def _matrix(modes, baselines, axes, current_round=None, *, confirmation=False):
    yield _row("Configuration / metric", [_mode_title(mode, baselines, axes) for mode in modes])
    yield _row("---", ["---"] * len(modes))
    keys = {key for mode in modes for key in mode.parameters}
    for key in dict.fromkeys((*CONFIG_LABELS, *sorted(keys))):
        if key in keys:
            yield _row(CONFIG_LABELS.get(key, key), [_label(key, mode.parameters.get(key)) for mode in modes])
    if not confirmation:
        yield _row("Measurement round", [
            f"Round {mode.round_number} ({'new' if mode.round_number == current_round else 'reused'})"
            for mode in modes
        ])
    yield _row("Status", [mode.status.capitalize() for mode in modes])
    for key, label in (("decode_tps", "Decode TPS"), ("prefill_tps", "Prefill TPS"), ("ttft_ms", "TTFT (ms)"),
                       ("tpot_ms", "TPOT (ms/token)"), ("package_j_per_100_tokens", "Package J/100 tokens")):
        yield _row(label, [f"{mode.metrics[key]:.2f}" if key in mode.metrics else None for mode in modes])
    if any("overall_pass_rate" in mode.metrics for mode in modes):
        yield _row("Held-out pass rate" if confirmation else "Development pass rate", [
            f"{mode.metrics['overall_pass_rate']:.1%}" if "overall_pass_rate" in mode.metrics else None
            for mode in modes
        ])
    if any("tinymmlu_accuracy" in mode.metrics for mode in modes):
        yield _row("TinyMMLU accuracy", [
            f"{mode.metrics['tinymmlu_accuracy']:.1%}" if "tinymmlu_accuracy" in mode.metrics else None for mode in modes
        ])
    for key, label, fmt in (
        ("draft_tokens_generated", "Draft tokens generated", ".0f"),
        ("draft_tokens_accepted", "Draft tokens accepted", ".0f"),
        ("draft_acceptance_rate", "Draft acceptance rate", ".1%"),
    ):
        if any(key in mode.metrics for mode in modes):
            yield _row(label, [format(mode.metrics[key], fmt) if key in mode.metrics else None for mode in modes])
    yield _row("Trace runs", [mode.traces for mode in modes])


def render_run_log(directory: Path, spec, feedback, recommendation) -> str:
    trials = {trial.candidate_id: trial for trial in feedback.trials}
    rounds = []
    followup_ids = set()
    for entry in sorted((directory / "advisor_rounds").glob("*.json"), key=lambda path: int(path.stem)):
        record = json.loads(entry.read_text(encoding="utf-8"))
        proposals = {f"c-{fingerprint(item['parameters'])}": item["parameters"] for item in record["proposals"]}
        followup_ids.update(proposals)
        rounds.append((int(entry.stem), proposals))

    def make_mode(number, candidate_id, parameters):
        trial = trials.get(candidate_id)
        if trial is None:
            return RunMode(parameters, number, {}, "PENDING", 0)
        return RunMode(parameters, number, trial.metrics, trial.status, trial.diagnostics.get("repeats", 0))

    baseline_trials = [trial for candidate_id, trial in trials.items() if candidate_id not in followup_ids]
    baseline_trials.sort(key=lambda trial: tuple(
        values.index(trial.parameters[key]) for key, values in spec.search_axes.items()
    ))
    baselines = {
        tuple(trial.parameters.get(key) for key in ("backend", "quantization", "decoding", "runtime")): trial.parameters
        for trial in baseline_trials
    }
    baseline = {trial.candidate_id: trial.parameters for trial in baseline_trials}
    knob_axes = tuple(key for key in (spec.followup_matrix or spec.matrix)
                      if key not in {"runtime", "backend", "quantization", "decoding"})
    modes = []
    lines = [f"# Run log · {feedback.experiment_id}", "",
             "Each column is a tested mode. Reused columns show the original measurements.", ""]
    for number, batch in [(0, baseline), *rounds]:
        title = "Initial matrix" if number == 0 else "Advisor follow-up"
        lines.extend([f"## Round {number} · {title}", ""])
        modes.extend(make_mode(number, cid, parameters) for cid, parameters in batch.items())
        lines.extend(_matrix(modes, baselines, knob_axes, number))
        lines.append("")

    if recommendation.confirmation_metrics:
        lines.extend([f"## Final confirmation · {recommendation.status}", ""])
        winner = trials[recommendation.selected_candidate_id]
        result = RunMode(winner.parameters, 0, recommendation.confirmation_metrics, recommendation.status, 0)
        lines.extend(_matrix([result], baselines, knob_axes, confirmation=True))
        lines.append("")
    return "\n".join(lines)
