import hashlib
import json
from itertools import product

from edgellm.core.capability import CapabilityResolver
from edgellm.core.schema import Candidate, CandidateProposal, ExperimentSpec, RunSpec, TrialSummary


def fingerprint(data) -> str:
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode(),
    ).hexdigest()


class Planner:
    def __init__(self, spec: ExperimentSpec, resolver: CapabilityResolver):
        self.spec = spec
        self.resolver = resolver

    def space(self) -> tuple[Candidate, ...]:
        axes = tuple(sorted(self.spec.matrix))
        candidates = {}
        for values in product(*(self.spec.matrix[axis] for axis in axes)):
            parameters = {**self.spec.fixed, **dict(zip(axes, values))}
            candidate = self._candidate(parameters)
            candidates[candidate.candidate_id] = candidate
        for row in self.spec.extra_rows:
            candidate = self._candidate(row)
            candidates.setdefault(candidate.candidate_id, candidate)
        return tuple(candidates.values())

    def _candidate(self, parameters, parent_id=None) -> Candidate:
        signature = fingerprint(parameters)
        excluded = any(
            all(type(parameters[key]) is type(value) and parameters[key] == value for key, value in rule.items())
            for rule in self.spec.exclude
        )
        reason = "Excluded by experiment constraint" if excluded else self.resolver.rejection(parameters)
        return Candidate(
            candidate_id=f"c-{signature}",
            proposal=CandidateProposal(proposal_id=f"p-{signature}", parameters=parameters, parent_candidate_id=parent_id),
            supported=reason is None, reason=reason,
        )

    def followups(self, parents: tuple[TrialSummary, ...], seen: set[str]) -> tuple[Candidate, ...]:
        axes = tuple(sorted(self.spec.followup_matrix))
        if not axes:
            return ()
        candidates = {}
        for parent in parents:
            if parent.status != "COMPLETED":
                continue
            for values in product(*(self.spec.followup_matrix[axis] for axis in axes)):
                parameters = {**parent.parameters, **dict(zip(axes, values))}
                candidate = self._candidate(parameters, parent.candidate_id)
                if candidate.supported and candidate.candidate_id not in seen:
                    candidates.setdefault(candidate.candidate_id, candidate)
        return tuple(candidates.values())

    def accept(self, proposal: CandidateProposal, legal: dict[str, Candidate]) -> Candidate:
        candidate_id = f"c-{fingerprint(proposal.parameters)}"
        candidate = legal.get(candidate_id)
        if candidate is None or not candidate.supported:
            raise ValueError(f"Search policy proposed an unsupported configuration: {proposal.parameters}")
        if proposal.parent_candidate_id != candidate.proposal.parent_candidate_id:
            raise ValueError("Proposal does not match the parent used to validate its configuration")
        return candidate.model_copy(update={"proposal": proposal})

    def runs(self, candidate: Candidate, schedule: str = "all"):
        if not candidate.supported:
            raise ValueError("Unsupported candidates cannot produce RunSpecs")
        for profile_name, profile in self.spec.profiles.items():
            if profile.schedule != schedule:
                continue
            for repeat in range(profile.repeats):
                yield RunSpec(
                    experiment_id=self.spec.experiment_id, candidate_id=candidate.candidate_id,
                    profile=profile_name, contributes_to_comparison=profile.contributes_to_comparison,
                    repeat=repeat, warmups=profile.warmups, collectors=profile.collectors,
                    parameters=candidate.proposal.parameters, workload=profile.workload,
                )
