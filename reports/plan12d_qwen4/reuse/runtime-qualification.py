"""Frozen configuration and reference tokenizer checks for the pinned Qwen4 STD build."""

import json
import os
from pathlib import Path
import subprocess
import sys


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def freeze(prior, out, name, plans, mode):
    seed = "smoke" if name in {"short", "context32k"} else name
    spec = read(prior / f"{seed}-spec.json")
    deployment = read(prior / f"{seed}-deployment.json")
    slot = read(prior / f"{seed}-slot-definition.json")
    deployment["name"] = f"qwen4-upstream-std-{name}"
    if mode == "local":
        deployment["name"] += "-local"
        deployment["environment"]["mode"] = mode
        del deployment["slurm"]
    spec["environment"]["deployment_profile"] = deployment["name"]
    engine = deployment["engine"]
    engine["binary"] = str(out / "build/bin/llama-server")
    engine["capabilities"] = [c for c in engine["capabilities"] if not c.startswith("trace.")]
    trace = json.loads(spec["measurement"]["trace"])
    trace["required_channels"] = ["request"]
    spec["measurement"]["trace"] = json.dumps(trace)
    args = engine["launch"]["args"]
    if "--load-mode" in args:
        i = args.index("--load-mode")
        del args[i:i + 2]  # Keep upstream auto load mode for this qualification.
    if name == "context32k":
        args[args.index("-c") + 1] = "32768"
        prompts = [
            ("initial", "Reply with the word amber only."),
            ("repeat", "Reply with the word amber only."),
            ("changed", "Reply with the word cobalt only."),
        ]
        spec["workload"]["input"] = {
            "requests": [{
                "request_id": key, "messages": [{"role": "user", "content": content}],
            } for key, content in prompts],
        }
    slot["profile"] = "QWEN4-REQUEST"
    slot["comparison_group_id"] = f"qwen4-runtime-fix-{name}-{mode}"
    slot["configuration"]["run_name"] = deployment["name"]
    for kind, payload in (("spec", spec), ("deployment", deployment), ("slot-definition", slot)):
        write(plans / f"{name}-{kind}.json", payload)


def vocab(out, model):
    from tokenizers import AddedToken
    from qwen4_reference.tokenization_qwen4 import Qwen4Tokenizer

    source = out / "qwen4_reference"
    config = read(source / "tokenizer_config.json")
    special = {int(key): AddedToken(**value) for key, value in config["added_tokens_decoder"].items()}
    reference = Qwen4Tokenizer(str(source / "tiktoken.model"), added_tokens_decoder=special)
    cases = [
        "Name the capital of France.",
        "你好，世界！ 東京と서울 🌏",
        "  two spaces\tand a tab\n\nlast line\n",
        '00012 1234567890 １２３ -4.500e+13',
        'def f(x):\n    return {"name": "", "x": x}\n',
        '<tool_call>\n{"name":"lookup","arguments":{"term":""}}\n</tool_call>',
        "<|im_start|>user\n你好<|im_end|>\n<|im_start|>assistant\n",
    ]
    results = []
    with (out / f"tokenizer-runtime-{os.environ['SLURM_JOB_ID']}.log").open("x") as log:
        for text in cases:
            expected = reference.encode(text, allow_special_tokens=True)
            actual = subprocess.run(
                [str(out / "build/bin/llama-tokenize"), "-m", model,
                 "--ids", "--no-bos", "--no-escape", "--stdin"],
                input=text, text=True, stdout=subprocess.PIPE, stderr=log, check=True,
            )
            results.append({"text": text, "reference_ids": expected, "gguf_ids": json.loads(actual.stdout)})
    write(out / "tokenizer-parity.json", results)
    if any(row["reference_ids"] != row["gguf_ids"] for row in results):
        raise SystemExit("Qwen4 reference token IDs differ; see tokenizer-parity.json")


if __name__ == "__main__":
    _, action, *args = sys.argv
    if action == "freeze":
        freeze(Path(args[0]), Path(args[1]), args[2], Path(args[3]), args[4])
    elif action == "vocab":
        vocab(Path(args[0]), args[1])
    else:
        raise SystemExit(f"Unrecognized action: {action}")
