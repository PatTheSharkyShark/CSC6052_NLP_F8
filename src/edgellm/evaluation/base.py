from typing import Protocol

from edgellm.core.schema import InferenceOutput, TaskSample, TaskScore


class TaskEvaluator(Protocol):
    scorer: str

    def score(self, sample: TaskSample, output: InferenceOutput) -> TaskScore: ...
