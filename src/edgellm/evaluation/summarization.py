import re

from pydantic import Field

from edgellm.core.schema import Record, TaskScore


class RougeSettings(Record):
    pass_threshold: float = Field(ge=0, le=1)


class RougeLEvaluator:
    scorer = "summarization"

    def __init__(self, settings: RougeSettings, base):
        self.threshold = settings.pass_threshold

    def score(self, sample, output):
        def tokens(text):
            return re.findall(r"[a-z0-9]+", text.lower())

        answer = tokens(output.text)
        reference = tokens(sample.reference["summary"])
        previous = [0] * (len(reference) + 1)
        for term in answer:
            current = [0]
            for index, target in enumerate(reference, 1):
                current.append(previous[index - 1] + 1 if term == target else max(previous[index], current[-1]))
            previous = current
        denominator = len(answer) + len(reference)
        value = 2 * previous[-1] / denominator if denominator else 0.0
        return TaskScore(sample_id=sample.sample_id, metric="rouge_l_f1", value=value,
                         method=f"rouge_l_ascii_f1_v1_threshold_{self.threshold:g}", passed=value >= self.threshold)
