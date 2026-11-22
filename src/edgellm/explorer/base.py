from typing import Protocol

from edgellm.core.schema import Candidate, CandidateProposal, ResearchGoal, TrialSummary


class SearchPolicy(Protocol):
    def propose(
        self, goal: ResearchGoal, legal_space: tuple[Candidate, ...],
        trial_history: tuple[TrialSummary, ...],
    ) -> CandidateProposal | None: ...
