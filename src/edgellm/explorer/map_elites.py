from collections import defaultdict
from pathlib import Path
from random import Random

from pydantic import Field

from edgellm.analysis.pareto import objective_values
from edgellm.analysis.recommend import recommend
from edgellm.explorer.search import FeedbackSearchSettings, GridThenAdvisor


class MapElitesSettings(FeedbackSearchSettings):
    seed: int = Field(default=42, ge=0)
    round0_seed_count: int = Field(default=9, gt=0, exclude_if=lambda value: value == 9)
    llm_direct_only: bool = Field(default=False, exclude_if=lambda value: not value)
    round0_min_runtimes: int = Field(default=1, ge=1, exclude_if=lambda value: value == 1)
    corner_center_seeds: bool = False
    ranked_context: bool = False
    max_duplicate_retries: int = Field(default=1, ge=0)
    impact_report: bool = False
    resource_feedback: bool = Field(default=False, exclude_if=lambda value: not value)
    performance_guide: Path | None = Field(default=None, exclude_if=lambda value: value is None)
    deterministic_evidence: bool = Field(default=False, exclude_if=lambda value: not value)


def niche(parameters):
    # Use nominal precision for sampling so format aliases do not create extra strata.
    # Fingerprints and recorded parameters always keep the native format.
    families = {
        "HQQ8": "Q8_0", "Affine8": "Q8_0",
        "HQQ4": "Q4_K_M", "Affine4": "Q4_K_M", "Q4K": "Q4_K_M",
        "HQQ2": "IQ2_XS", "Affine2": "IQ2_XS", "Q2K": "IQ2_XS",
    }
    quant = parameters["quantization"]
    return families.get(quant, quant), parameters["decoding"]


def with_parent(candidate, parent_id):
    return candidate.model_copy(update={
        "proposal": candidate.proposal.model_copy(update={"parent_candidate_id": parent_id}),
    })


class MapElitesAdvisor(GridThenAdvisor):
    batch_size = 9

    def _groups(self, candidates):
        groups = defaultdict(list)
        for candidate in candidates:
            groups[niche(candidate.proposal.parameters)].append(candidate)
        return groups

    def _distance(self, left, right, axes):
        return sum(
            abs(values.index(left[key]) - values.index(right[key])) / (len(values) - 1)
            for key, values in axes.items() if len(values) > 1
        )

    def seeds(self, candidates, axes):
        if self.settings.corner_center_seeds or self.settings.round0_min_runtimes > 1:
            return tuple(candidate for candidate, _ in self.seed_strata(candidates, axes))
        pool = sorted((item for item in candidates if item.supported), key=lambda item: item.candidate_id)
        Random(self.settings.seed).shuffle(pool)
        groups = self._groups(pool)
        picked = []

        def score(candidate):
            values = candidate.proposal.parameters
            corners = sum(values[key] in (axis[0], axis[-1]) for key, axis in axes.items())
            distance = min((self._distance(values, other.proposal.parameters, axes) for other in picked), default=0)
            return corners, distance

        for group in groups.values():
            if len(picked) == self.settings.round0_seed_count:
                break
            picked.append(max(group, key=score))
        used = {candidate.candidate_id for candidate in picked}
        while len(picked) < self.settings.round0_seed_count and len(used) < len(pool):
            candidate = max((item for item in pool if item.candidate_id not in used), key=score)
            picked.append(candidate)
            used.add(candidate.candidate_id)
        return tuple(picked)

    def seed_strata(self, candidates, axes):
        rng = Random(self.settings.seed)
        pool = sorted((candidate for candidate in candidates if candidate.supported),
                      key=lambda candidate: candidate.candidate_id)
        minimum = self.settings.round0_min_runtimes
        if minimum > 1:
            available = {c.proposal.parameters.get("runtime") for c in pool} - {None}
            if min(self.settings.round0_seed_count, len(available)) < minimum:
                raise ValueError(f"Round 0 requires at least {minimum} distinct supported runtimes")
        groups = list(self._groups(pool).values())
        rng.shuffle(groups)
        rng.shuffle(pool)
        tie_order = {candidate.candidate_id: index for index, candidate in enumerate(pool)}
        ordered_axes = {name: values for name, values in axes.items()
                        if name not in {"quantization", "decoding", "flash_attention"} and len(values) > 1}
        used = set()
        picked = []

        def distance(candidate, region):
            parameters = candidate.proposal.parameters
            positions = [values.index(parameters[name]) / (len(values) - 1)
                         for name, values in ordered_axes.items()]
            return sum(abs(position - 0.5) if region == "center" else min(position, 1 - position)
                       for position in positions)

        count = min(self.settings.round0_seed_count, len(pool))
        covered = set()
        for index in range(count):
            region = "corner" if index % 2 == 0 else "center"
            group = groups[index] if index < len(groups) else pool
            # Preserve the original sampling order until every remaining slot is needed.
            if minimum > 1 and count - index == minimum - len(covered):
                missing = available - covered
                group = [c for c in pool if c.proposal.parameters.get("runtime") in missing]

            def score(candidate):
                nearest = min((self._distance(candidate.proposal.parameters, prior.proposal.parameters, axes)
                               for prior, _ in picked), default=0)
                return distance(candidate, region), -nearest, tie_order[candidate.candidate_id]

            chosen = min((candidate for candidate in group if candidate.candidate_id not in used), key=score)
            nominal = sum(0.5 / (len(values) - 1) for values in ordered_axes.values() if len(values) % 2 == 0)
            requested_distance = nominal if region == "center" else 0
            picked.append((chosen, {"candidate_id": chosen.candidate_id, "region": region,
                                    "distance": distance(chosen, region),
                                    "fallback": distance(chosen, region) > requested_distance + 1e-9}))
            used.add(chosen.candidate_id)
            if minimum > 1:
                runtime = chosen.proposal.parameters["runtime"]
                covered.add(runtime)
                picked[-1][1]["runtime"] = runtime
        return tuple(picked)

    def elites(self, feedback, goal, *, simulated):
        groups = defaultdict(list)
        for trial in feedback.trials:
            if trial.status == "COMPLETED":
                groups[niche(trial.parameters)].append(trial)
        elites = {}
        for cell, trials in groups.items():
            selected = recommend(tuple(trials), goal, simulated=simulated).selected_candidate_id
            elites[cell] = next((trial for trial in trials if trial.candidate_id == selected), None) or max(
                trials,
                key=lambda trial: (
                    trial.metrics.get("overall_pass_rate", -1),
                    objective_values(trial, goal.objectives)
                    if all(item.metric in trial.metrics for item in goal.objectives) else (),
                    trial.candidate_id,
                ),
            )
        return elites

    def anchor_options(self, remaining, elites, axes):
        if not elites:
            return ()
        options = []
        for cell, group in self._groups(remaining).items():
            elite = elites.get(cell)
            if elite is None:
                elite = next(iter(elites.values()))
            candidate = min(group, key=lambda item: (
                self._distance(item.proposal.parameters, elite.parameters, axes), item.candidate_id,
            ))
            options.append(with_parent(candidate, elite.candidate_id))
        if len(options) == 1 and len(remaining) > 1:
            parent = options[0].proposal.parent_candidate_id
            elite = next(trial for trial in elites.values() if trial.candidate_id == parent)
            extra = min((item for item in remaining if item.candidate_id != options[0].candidate_id), key=lambda item: (
                self._distance(item.proposal.parameters, elite.parameters, axes), item.candidate_id,
            ))
            options.append(with_parent(extra, parent))
        return tuple(options)

    def expand(self, anchors, remaining, elites, axes):
        if not anchors:
            return ()
        chosen = list(anchors)
        used = {item.candidate_id for item in chosen}
        groups = self._groups(remaining)

        def score(candidate):
            parameters = candidate.proposal.parameters
            anchor = min(anchors, key=lambda item: self._distance(parameters, item.proposal.parameters, axes))
            distance = self._distance(parameters, anchor.proposal.parameters, axes)
            elite = elites.get(niche(parameters))
            local = self._distance(parameters, elite.parameters, axes) if elite else 0
            return distance, local, candidate.candidate_id

        def select(group):
            candidate = min(group, key=score)
            anchor = min(anchors, key=lambda item: self._distance(
                candidate.proposal.parameters, item.proposal.parameters, axes,
            ))
            proposal = with_parent(candidate, anchor.candidate_id).proposal
            chosen.append(candidate.model_copy(update={
                "proposal": proposal.model_copy(update={"rationale": "MAP-Elites neighbor of an Advisor anchor"}),
            }))
            used.add(candidate.candidate_id)

        covered = {niche(item.proposal.parameters) for item in chosen}
        for cell, group in groups.items():
            available = [item for item in group if item.candidate_id not in used]
            if cell not in covered and available and len(chosen) < self.batch_size:
                select(available)
        while len(chosen) < self.batch_size and len(used) < len(remaining):
            select(item for item in remaining if item.candidate_id not in used)
        return tuple(chosen)

    def admit_anchor(self, planner, proposal, legal_anchors):
        return planner.accept(proposal, legal_anchors)
