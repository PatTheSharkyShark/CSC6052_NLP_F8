"""Summarize matched replay totals, preserving first-attempt and retry denominators."""
import json
from collections import Counter
from pathlib import Path
from statistics import median

folder=Path(__file__).resolve().parent
rows=json.loads((folder/"replay_comparison.json").read_text())
assert len(rows)==6
for snapshot in {row["snapshot"] for row in rows}:
    matched=[row for row in rows if row["snapshot"]==snapshot]
    assert {row["variant"] for row in matched}=={"v1","v2"}
    assert len({row["common_f0_sha256"] for row in matched})==1

lines=["# Matched Decision Contract Replay","",
       "Three previously unused 12c inputs were frozen by SHA-256 before replay. Both variants used the same pinned model "
       "and builds, 64K context, 4,096 output tokens, deterministic sampling and at most two policy retries. "
       "v2 adds deterministic summaries and uses ID-only references. No proposal triggered a hardware measurement in this replay.",
       "", "| Variant | Scope | Requests | Proposals | Valid | Duplicate | Evidence rejections | Complete generations | Total prompt tokens | Total output tokens | Median request s |",
       "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
by_reason={}
for variant in ("v1","v2"):
    requests=[attempt for row in rows if row["variant"]==variant for attempt in row["attempts"]]
    for scope,subset in (("first",[r for r in requests if r["index"]==0]),("all",requests)):
        events=[event for request in subset for event in request["validation"]]
        completions=[entry for request in subset for entry in request["completions"]]
        reason=Counter(event["reason"] for event in events if not event["accepted"])
        by_reason[f"{variant}/{scope}"]=dict(reason)
        valid=sum(event["accepted"] for event in events)
        refs=sum(n for code,n in reason.items() if "evidence" in code or code=="stale_f0")
        complete=sum("parsed_response" in entry for entry in completions)
        uses=[entry.get("usage") or {} for entry in completions]
        lines.append(f"| {variant} | {scope} | {len(subset)} | {len(events)} | {valid}/{len(events)} | {reason['duplicate']} | "
                     f"{refs} | {complete}/{len(completions)} | {sum(x.get('prompt_tokens',0) for x in uses)} | "
                     f"{sum(x.get('completion_tokens',0) for x in uses)} | {median(r['elapsed_s'] for r in subset):.2f} |")
lines += ["", "## Per-input results", "", "| Snapshot | Contract | Attempts | Valid/new | Actual input-token range | Rejections |",
          "|---|---|---:|---:|---:|---|"]
for row in rows:
    attempts=row["attempts"]
    events=[item for attempt in attempts for item in attempt["validation"]]
    counts=[entry["input_tokens"] for attempt in attempts for entry in attempt["completions"]]
    failures=Counter(item["reason"] for item in events if not item["accepted"])
    for attempt in attempts:
        if attempt.get("error"):
            failures["generation_or_budget_error"]+=1
    lines.append(f"| {row['snapshot']} | {row['variant']} | {len(attempts)} | "
                 f"{sum(item['accepted'] for item in events)}/{len(events)} | "
                 f"{f'{min(counts)}–{max(counts)}' if counts else 'Unavailable'} | "
                 f"{', '.join(f'{key}: {number}' for key,number in sorted(failures.items())) or 'None'} |")
lines.extend(["", "[Independent semantic rubric and errors](replay-semantics.md) · "
              "[Frozen inputs and hashes](selection.json) · [Raw responses and exact fitted inputs](replay_comparison.json)"])
(folder/"replay_comparison.md").write_text("\n".join(lines)+"\n")
(folder/"replay_rejections.json").write_text(json.dumps(by_reason,indent=2)+"\n")
