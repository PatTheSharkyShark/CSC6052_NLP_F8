import re

from edgellm.core.schema import InferenceOutput, TaskSample, TaskScore


def _follows(instruction: str, args: dict, text: str) -> bool:
    # Match the strict checker semantics for the configured upstream IFEval instructions.
    if instruction == "keywords:forbidden_words":
        return all(not re.search(r"\b" + word + r"\b", text, re.IGNORECASE) for word in args["forbidden_words"])
    if instruction == "keywords:existence":
        return all(re.search(keyword, text, re.IGNORECASE) for keyword in args["keywords"])
    if instruction == "startend:end_checker":
        return text.strip().strip('"').lower().endswith(args["end_phrase"].strip().lower())
    raise ValueError(f"Unsupported IFEval instruction type: {instruction}")


class IFEvalEvaluator:
    scorer = "ifeval"

    def score(self, sample: TaskSample, output: InferenceOutput) -> TaskScore:
        instructions = sample.reference["instruction_ids"]
        args = sample.reference["kwargs"]
        if not instructions or len(instructions) != len(args):
            raise ValueError(f"Invalid IFEval instruction metadata: {sample.sample_id}")
        checks = [_follows(instruction, values, output.text) for instruction, values in zip(instructions, args)]
        passed = bool(output.text.strip()) and all(checks)
        return TaskScore(
            sample_id=sample.sample_id, metric="ifeval_prompt_strict",
            value=float(passed), method="ifeval_strict_subset_v1", passed=passed,
        )
