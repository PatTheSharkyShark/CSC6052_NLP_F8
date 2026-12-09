"""Summarize available results without selecting a profile from counts alone."""
import json
from pathlib import Path
root = Path(__file__).resolve().parent
inputs = {
    "Baseline": root.parent / "plan12d_reasoning/replay.json",
    "Extended-2X": root / "extended-2x/replay.json",
    "Extended-3X": root / "extended-3x/replay.json",
}
lines = ["# Budget qualification receipts", "",
         "Baseline reuses prior receipts on the same frozen inputs. Long capacity probes use separate synthetic padding and are excluded from semantic comparisons.", "",
         "| Profile | F0 | Input | Reasoning* | Final* | Finish | Valid proposals | Seconds |",
         "|---|---|---:|---:|---:|---|---:|---:|"]
for name, path in inputs.items():
    for record in json.loads(path.read_text()) if path.is_file() else ():
        c = record["completions"][-1] if record["completions"] else {}
        events = record["events"]
        lines.append(f"| {name} | {record['snapshot']} | {c.get('input_tokens','—')} | "
                     f"{c.get('retokenized_reasoning_tokens','—')} | {c.get('retokenized_final_tokens','—')} | "
                     f"{c.get('finish_reason','Unavailable')} | {sum(x['accepted'] for x in events)}/{len(events)} | "
                     f"{record['elapsed_s']:.2f} |")
lines += ["", "*Reasoning and final counts retokenize extracted text. Provider usage and all generations are retained in the raw receipts.", "",
          "Semantic review and profile selection are separate from execution and proposal validity."]
(root/"qualification.md").write_text("\n".join(lines)+"\n")
