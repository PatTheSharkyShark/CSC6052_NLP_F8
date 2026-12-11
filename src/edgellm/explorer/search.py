import json
import subprocess
from pathlib import Path

from pydantic import Field

from edgellm.analysis.feedback_evidence import expose_submitted_pairs, exposed_summary
from edgellm.core.schema import Candidate, CandidateProposal, FeedbackSummary, Record, ResearchGoal
from edgellm.explorer.grid import GridSearch
from edgellm.explorer.local_advisor import AdvisorSettings, LocalAdvisor


HISTORY_TRACE_SIGNALS = {
    "cpu": "perf_context_switches", "rocm": "kernel_duration_ms", "vulkan": "gpu_activity_peak_pct",
}
HISTORY_STATUSES = ("COMPLETED", "FAILED", "INVALID", "UNSUPPORTED", "PENDING")


def fit_advisor_prompt(instruction, payload, count_tokens, input_limit, budget):
    history = payload["test_history"]
    rows = history["rows"]
    latest = set(payload["previous_round_candidate_ids"])
    max_omitted = max(0, len(rows) - max(1, len(latest)))

    def render(omitted):
        history.update(rows=rows[omitted:], total_rows=len(rows), oldest_rows_omitted=omitted)
        expose_submitted_pairs(payload)
        text = instruction + "\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        tokens = count_tokens(text)
        budget.update(input_tokens=tokens, input_token_limit=input_limit, oldest_rows_omitted=omitted)
        return text, tokens

    prompt, tokens = render(0)
    if tokens <= input_limit:
        return prompt
    recent_details = [item for item in payload["measured_candidates"] if item["candidate_id"] in latest]
    if len(recent_details) < len(payload["measured_candidates"]):
        payload["measured_candidates"] = recent_details
        prompt, tokens = render(0)
        if tokens <= input_limit:
            return prompt
    low, high = 0, max_omitted
    while high - low > 1:
        midpoint = (low + high) // 2
        _, tokens = render(midpoint)
        if tokens <= input_limit:
            high = midpoint
        else:
            low = midpoint
    prompt, tokens = render(high)
    if tokens > input_limit:
        raise ValueError(f"Advisor context cannot fit the latest evidence ({tokens} tokens, {input_limit} available)")
    return prompt


def fit_ranked_prompt(instruction, payload, count_tokens, input_limit, budget, *, ranked, recent):
    summary = payload.get("decision_summary")

    def render():
        if summary is not None:
            payload["decision_summary"] = exposed_summary(
                summary, {row["candidate_id"] for row in payload["measured_candidates"]})
        expose_submitted_pairs(payload)
        prompt = instruction + "\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return prompt, count_tokens(prompt)

    prompt, tokens = render()
    if tokens <= input_limit:
        budget.update(input_tokens=tokens, input_token_limit=input_limit, mode="full")
        return prompt

    history = payload["test_history"]
    rows = dict(zip(recent, history["rows"], strict=True))
    details = {item["candidate_id"]: item for item in payload["measured_candidates"]}
    pairs = payload.get("pair_evidence")
    single_axis_changes = payload.get("measured_single_axis_changes") if pairs is not None else None
    seen = set()
    chosen = {}

    def select(ids):
        kept = seen | set(ids)
        kept_order = [candidate_id for candidate_id in recent if candidate_id in kept]
        history.update(rows=[rows[candidate_id] for candidate_id in kept_order],
                       row_candidate_ids=kept_order, total_rows=len(rows))
        payload["measured_candidates"] = [details[candidate_id] for candidate_id in kept_order
                                          if candidate_id in details]
        if pairs is not None:
            payload["pair_evidence"] = [pair for pair in pairs if all(cid in kept for cid in pair["candidate_ids"])]
        if single_axis_changes is not None:
            payload["measured_single_axis_changes"] = {
                details[cid]["parent"]: single_axis_changes[details[cid]["parent"]]
                for cid in kept_order if cid in details and details[cid]["parent"] in single_axis_changes
            }
        return render()

    _, fixed_tokens = select(())
    if fixed_tokens > input_limit:
        raise ValueError(f"Advisor fixed prompt needs {fixed_tokens} tokens, {input_limit} available")
    current = fixed_tokens
    if summary and ranked:
        _, leader_tokens = select(ranked[:1])
        if leader_tokens <= input_limit:
            seen.add(ranked[0])
            current = leader_tokens
    free = input_limit - current
    for name, order, divisor in (("best", ranked, 3), ("recent", reversed(recent), 3),
                                 ("worst", reversed(ranked), 6)):
        options = [candidate_id for candidate_id in order if candidate_id not in seen]
        cap = min(input_limit, current + free // divisor)
        low, high = 0, len(options) + 1
        while high - low > 1:
            midpoint = (low + high) // 2
            _, test_tokens = select(options[:midpoint])
            if test_tokens <= cap:
                low = midpoint
            else:
                high = midpoint
        picked = options[:low]
        _, current = select(picked)
        seen.update(picked)
        chosen[name] = {"candidate_ids": picked, "token_budget": free // divisor}
    prompt, tokens = select(())
    if tokens > input_limit:
        raise ValueError(f"Ranked Advisor prompt needs {tokens} tokens, {input_limit} available")
    budget.update(input_tokens=tokens, input_token_limit=input_limit, mode="ranked",
                  fixed_tokens=fixed_tokens, groups=chosen, reserved_tokens=free // 6)
    return prompt


class FeedbackSearchSettings(Record):
    advisor: AdvisorSettings
    stable_winner_rounds: int = Field(default=3, ge=1)
    stop_on_stable_with_budget: bool = False
    trace_followups: bool = False
    # Keep explicit limits readable when resuming a pinned legacy experiment.
    max_rounds: int | None = Field(default=None, ge=1)
    max_candidates: int | None = Field(default=None, ge=1, le=6)
    round_size: int = Field(default=2, ge=1, le=2)
    option_limit: int = Field(default=16, ge=2, le=24)


class GridThenAdvisor(GridSearch):
    def __init__(self, settings: FeedbackSearchSettings, base: Path):
        self.settings = settings
        self.advisor = LocalAdvisor(settings.advisor, base)

    def _bounded_options(self, feedback: FeedbackSummary, candidates: tuple[Candidate, ...]):
        history = {trial.candidate_id: trial for trial in feedback.trials}
        groups = {}
        for candidate in candidates:
            parent = candidate.proposal.parent_candidate_id
            groups.setdefault(parent, []).append(candidate)
        order = sorted(groups, key=lambda parent: (-history[parent].metrics.get("decode_tps", 0), parent))
        return tuple(
            groups[parent][position] for position in range(max(map(len, groups.values()), default=0))
            for parent in order if position < len(groups[parent])
        )[:self.settings.option_limit]

    def _test_history(self, feedback, candidate_rounds, allowed_axes, metrics):
        trials = {trial.candidate_id: trial for trial in feedback.trials}
        cells = list(dict.fromkeys(
            (trials[key].parameters.get("backend"), trials[key].parameters.get("quantization"))
            for key in candidate_rounds
        ))
        scales = {name: 1000 if name.endswith("_rate") or name.startswith("pass_rate_") else 1
                  for name in metrics}
        if "decode_tps" in scales:
            scales["decode_tps"] = 10
        for name in ("tpot_ms", "package_j_per_100_tokens"):
            if name in scales:
                scales[name] = 1000
        rows = []
        for candidate_id, number in candidate_rounds.items():
            trial = trials[candidate_id]
            diagnostics = trial.diagnostics
            signals = {feature["signal"]: round(feature["median"]) for feature in diagnostics.get("features", [])}
            parameters = trial.parameters
            backend = parameters.get("backend")
            rows.append([
                number, HISTORY_STATUSES.index(trial.status), cells.index((backend, parameters.get("quantization"))),
                *(values.index(parameters[name]) if parameters.get(name) in values else None
                  for name, values in allowed_axes.items()),
                *(round(trial.metrics[name] * scales[name]) if name in trial.metrics else None for name in metrics),
                diagnostics.get("repeats", 0),
                signals.get(HISTORY_TRACE_SIGNALS.get(backend)),
            ])
        return {
            "columns": ["round", "status", "cell", *allowed_axes, *metrics, "trace_repeats", "trace_median"],
            "statuses": HISTORY_STATUSES,
            "cells": cells,
            "metric_divisors": scales,
            "trace_signal_by_backend": HISTORY_TRACE_SIGNALS,
            "rows": rows,
        }

    def _round_payload(self, goal, feedback, allowed_axes, current_round, limit,
                       previous_round_ids, candidate_rounds, detailed_ids):
        metric_names = {item.metric for item in (*goal.objectives, *goal.constraints)} | {"prefill_tps", "overall_pass_rate"}
        metric_names.update(
            name for trial in feedback.trials for name in trial.metrics
            if name in {"draft_tokens_generated", "draft_tokens_accepted", "draft_acceptance_rate"}
        )
        history_metrics = sorted(metric_names | {
            name for trial in feedback.trials for name in trial.metrics if name.startswith("pass_rate_")
        })
        history = [
            {
                "candidate_id": trial.candidate_id,
                "status": trial.status,
                "parameters": {name: value for name, value in trial.parameters.items()
                               if name in allowed_axes or name in {"backend", "quantization"}},
                "metrics": {name: round(value, 6) for name, value in trial.metrics.items() if name in metric_names},
                "evidence_run_ids": trial.run_ids[:3],
                "diagnostics": {
                    **{key: trial.diagnostics[key] for key in ("status", "repeats", "evidence_run_ids")
                       if key in trial.diagnostics},
                    "features": [
                        {"signal": feature["signal"], "median": round(feature["median"], 4),
                         "stdev": round(feature["stdev"], 4) if feature["stdev"] is not None else None}
                        for feature in trial.diagnostics.get("features", [])[:8]
                    ],
                },
            }
            for trial in feedback.trials if trial.candidate_id in detailed_ids
        ]
        return {
            "schema_version": "1.0", "experiment_id": feedback.experiment_id, "round": current_round,
            "objective": goal.model_dump(mode="json"), "measured_candidates": history,
            "previous_round_candidate_ids": previous_round_ids,
            "test_history": self._test_history(
                feedback, candidate_rounds, allowed_axes, history_metrics,
            ),
            "allowed_axes": allowed_axes,
            "max_proposals": limit,
        }

    def propose_round(
        self, goal: ResearchGoal, feedback: FeedbackSummary, candidates: tuple[Candidate, ...],
        allowed_axes: dict, current_round: int, limit: int, log_path: Path, *,
        previous_round_ids: tuple[str, ...], candidate_rounds: dict[str, int],
    ) -> tuple[dict, tuple[CandidateProposal, ...]]:
        options = self._bounded_options(feedback, candidates)
        allowed = {candidate.candidate_id: candidate.proposal for candidate in options}
        short_ids = {f"pick-{index:02d}": candidate_id for index, candidate_id in enumerate(allowed, 1)}
        detailed_ids = set(previous_round_ids)
        detailed_ids.update(proposal.parent_candidate_id for proposal in allowed.values())
        payload = self._round_payload(goal, feedback, allowed_axes, current_round, limit,
                                      previous_round_ids, candidate_rounds, detailed_ids)
        payload["options"] = [{
            "option_id": alias, "candidate_id": key, "parent_candidate_id": proposal.parent_candidate_id,
            "cell": [proposal.parameters.get(name) for name in ("backend", "quantization")],
            "settings": {name: proposal.parameters[name] for name in allowed_axes},
        } for alias, key in short_ids.items() for proposal in (allowed[key],)]
        selected, rejected, prompt_budget = {}, [], {}
        source = "local_advisor"
        if options:
            instruction = (
                f"Choose up to {limit} distinct candidates from the options in this JSON evidence. "
                "Use measured throughput, latency, quality and available diagnostic evidence. "
                "test_history contains all prior runs by configuration with rows in round order. "
                "Read its columns. Status, cell, and knob values are zero-based indexes "
                "into statuses, cells (backend/quantization pairs), and allowed_axes respectively. "
                "Divide metrics by metric_divisors and interpret trace_median using trace_signal_by_backend. "
                "Use measured_candidates to find fresh trace summaries for previous_round_candidate_ids. "
                "In each reply's candidate_id field, return the exact short option_id (such as pick-01) "
                "and include a short rationale."
            )
            try:
                reply = self.advisor.propose(
                    lambda count, limit: fit_advisor_prompt(instruction, payload, count, limit, prompt_budget),
                    log_path,
                )
                for suggestion in reply.proposals:
                    key = short_ids.get(suggestion.candidate_id, suggestion.candidate_id)
                    if key not in allowed or key in selected or len(selected) >= limit:
                        rejected.append(key)
                    else:
                        selected[key] = allowed[key].model_copy(update={"rationale": suggestion.rationale})
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, KeyError) as error:
                rejected.append(f"{type(error).__name__}: {error}")
            if not selected:
                source = "deterministic_fallback"
            if len(selected) < limit:
                for key, proposal in allowed.items():
                    if len(selected) >= limit:
                        break
                    if key not in selected:
                        selected[key] = proposal.model_copy(update={"rationale": "Deterministic fallback from validated options"})
        if self.advisor.active:
            raise RuntimeError("Advisor process remained active after proposal generation")
        return {
            "feedback": payload, "source": source, "rejected": rejected, "advisor_pid": self.advisor.pid,
            "advisor_stopped": True, "prompt_budget": prompt_budget,
        }, tuple(selected.values())
