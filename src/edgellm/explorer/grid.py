from edgellm.core.schema import Candidate, CandidateProposal, ResearchGoal, TrialSummary


class GridSearch:
    def propose(
        self, goal: ResearchGoal, legal_space: tuple[Candidate, ...],
        trial_history: tuple[TrialSummary, ...],
    ) -> CandidateProposal | None:
        tried = {trial.candidate_id for trial in trial_history if trial.status != "PENDING"}
        return next(
            (candidate.proposal for candidate in legal_space if candidate.supported and candidate.candidate_id not in tried),
            None,
        )
