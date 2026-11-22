import json

from edgellm.core.schema import TaskScore


class BFCLEvaluator:
    scorer = "bfcl"

    def score(self, sample, output):
        passed = False
        try:
            call = json.loads(output.text)
        except json.JSONDecodeError:
            call = {}
        if (isinstance(call, dict) and set(call) == {"name", "arguments"}
                and isinstance(call["name"], str) and isinstance(call["arguments"], dict)):
            arguments = call["arguments"]
            for expected in sample.reference["calls"]:
                if call["name"] not in expected:
                    continue
                admissible = expected[call["name"]]
                passed = set(arguments) <= admissible.keys() and all(
                    (key not in arguments and "" in values)
                    or (key in arguments and any(type(arguments[key]) is type(value) and arguments[key] == value for value in values))
                    for key, values in admissible.items()
                )
                if passed:
                    break
        return TaskScore(sample_id=sample.sample_id, metric="bfcl_structured_accuracy", value=float(passed),
                         method="bfcl_v4_simple_python_json_v1", passed=passed)
