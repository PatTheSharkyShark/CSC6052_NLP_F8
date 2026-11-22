import json
import subprocess
from pathlib import Path

from pydantic import Field

from edgellm.core.schema import Candidate, CandidateProposal, FeedbackSummary, Record, ResearchGoal
from edgellm.explorer.grid import GridSearch
from edgellm.explorer.local_advisor import AdvisorSettings, LocalAdvisor


class FeedbackSearchSettings(Record):
    advisor: AdvisorSettings
    max_rounds: int = Field(default=3, ge=1, le=3)
    max_candidates: int = Field(default=6, ge=1, le=6)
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

    def propose_round(
        self, goal: ResearchGoal, feedback: FeedbackSummary, candidates: tuple[Candidate, ...],
        allowed_axes: dict, current_round: int, remaining: int, log_path: Path,
    ) -> tuple[dict, tuple[CandidateProposal, ...]]:
        options = self._bounded_options(feedback, candidates)
        allowed = {candidate.candidate_id: candidate.proposal for candidate in options}
        short_ids = {f"pick-{index:02d}": candidate_id for index, candidate_id in enumerate(allowed, 1)}
        parents = {proposal.parent_candidate_id for proposal in allowed.values()}
        metric_names = {item.metric for item in (*goal.objectives, *goal.constraints)} | {"prefill_tps", "overall_pass_rate"}
        history = [
            {
                "candidate_id": trial.candidate_id,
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
            for trial in feedback.trials if trial.status == "COMPLETED" and trial.candidate_id in parents
        ]
        payload = {
            "schema_version": "1.0", "experiment_id": feedback.experiment_id, "round": current_round,
            "objective": goal.model_dump(mode="json"), "measured_candidates": history,
            "tested_candidate_ids": [trial.candidate_id for trial in feedback.trials if trial.status != "PENDING"],
            "unsupported_candidates": [trial.candidate_id for trial in feedback.trials if trial.status == "UNSUPPORTED"],
            "allowed_axes": allowed_axes,
            "remaining_budget": {"new_candidates": remaining, "advisor_rounds": self.settings.max_rounds - current_round + 1},
            "options": [{
                "option_id": alias, "candidate_id": key, "parent_candidate_id": proposal.parent_candidate_id,
                "settings": {name: proposal.parameters[name] for name in allowed_axes},
            } for alias, key in short_ids.items() for proposal in (allowed[key],)],
        }
        limit = min(remaining, self.settings.round_size)
        selected, rejected = {}, []
        source = "local_advisor"
        if options:
            prompt = (
                f"Choose up to {limit} distinct candidates from the options in this JSON evidence. "
                "Use measured throughput, latency, quality and available diagnostic evidence. "
                "In each reply's candidate_id field, return the exact short option_id (such as pick-01) "
                "and include a short rationale.\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            )
            try:
                reply = self.advisor.propose(prompt, log_path)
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
            "advisor_stopped": True,
        }, tuple(selected.values())
