import re

from edgellm.core.schema import InferenceOutput, TaskSample, TaskScore


class TinyMMLUEvaluator:
    scorer = "tinymmlu"

    def score(self, sample: TaskSample, output: InferenceOutput) -> TaskScore:
        answer = re.fullmatch(r"\s*(?:answer\s*:\s*)?([A-D])[.)]?\s*", output.text, flags=re.I)
        passed = answer is not None and answer[1].upper() == sample.reference["choice"]
        return TaskScore(
            sample_id=sample.sample_id, metric="tinymmlu_accuracy",
            value=float(passed), method="choice_letter_v1", passed=passed,
        )
