import json
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from statistics import median
from typing import Literal
from uuid import uuid4

from pydantic import Field, create_model, field_validator

from edgellm.analysis.recommend import PACKAGE_ENERGY
from edgellm.core.planner import fingerprint
from edgellm.core.schema import Record
from edgellm.explorer.local_advisor import AdvisorSettings, LocalAdvisor
from edgellm.storage.artifacts import write_atomic


METRICS = ("overall_pass_rate", "tpot_ms", PACKAGE_ENERGY, "decode_tps", "ttft_ms")


class AxisInterpretation(Record):
    claims: tuple[str, ...] = Field(min_length=1, max_length=3)

    @field_validator("claims")
    @classmethod
    def unique_claims(cls, claims):
        if len(claims) != len(set(claims)):
            raise ValueError("Duplicate measured pair references")
        return claims


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path, value):
    write_atomic(path, json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def _stage_evidence(diagnostics):
    stages = defaultdict(list)
    for row in diagnostics.get("requests", []):
        if log := row.get("draft_side_log"):
            stages["native_draft_generation_ms"].append(log["delta"]["draft_generation_ms"])
        for name, layer in row.get("rocprof_windows", {}).items():
            if window := layer.get("post_first_token"):
                stages[f"{name}_post_first_token_union_ms"].append(window["union_ms"])
        http = row.get("http_timings") or {}
        if "draft_n" in http:
            stages["http_draft_n"].append(http["draft_n"])
            stages["http_draft_n_accepted"].append(http["draft_n_accepted"])
        if cpu := row.get("perf_cpu_clock_samples"):
            stages["perf_cpu_clock_samples"].append(cpu["request"])
    return {name: median(values) for name, values in sorted(stages.items())}


def collect_impact(root, spec, snapshot, report):
    records, attempts, final, scores = {}, [], {}, {}
    seeds = set(snapshot["seed_ids"])
    policies = report["policies"]
    if set(policies) != {"llm_guided_search", "heuristic_local_search"}:
        raise ValueError("Impact analysis requires both feedback policies")
    pairs = {axis: [] for axis in spec.matrix}
    paired = set()
    for policy, result in policies.items():
        base = root / policy / spec.experiment_id
        if result["final"]["status"] == "PROVISIONAL" or not (base / "analysis/feedback_stop.json").is_file():
            raise ValueError("Impact analysis requires both branches to finish independent confirmation")
        final[policy] = result["final"]
        if (path := base / "analysis/evaluation.jsonl").is_file():
            with path.open() as stream:
                for line in stream:
                    row = json.loads(line)
                    key = row["run_id"], row["sample_id"], row["metric"]
                    scores.setdefault(key, row)
        for path in sorted((base / "advisor_rounds").glob("*.json")):
            decision = _read(path)
            attempts.append({"policy": policy, "round": int(path.stem), "source": str(path.relative_to(root)),
                             "events": decision["proposal_events"], "proposals": decision["proposals"]})
        arm = []
        for row in _read(base / "analysis/feedback.json")["trials"]:
            cid = row["candidate_id"]
            key = f"round0/{cid}" if cid in seeds else f"{policy}/{cid}"
            if key not in records:
                diagnostics = row["diagnostics"]
                records[key] = {
                    **row, "policy": key.split("/")[0], "directory": str(base.relative_to(root)),
                    "stage_medians": _stage_evidence(diagnostics),
                }
            if row["status"] == "COMPLETED" and not row["missing"].get("profiles"):
                arm.append(key)
        for axis, values in spec.matrix.items():
            strata = defaultdict(list)
            for key in arm:
                row = records[key]
                settings = tuple(sorted((name, value) for name, value in row["parameters"].items() if name != axis))
                strata[row["partition"], settings].append(key)
            for group in strata.values():
                for a, b in combinations(sorted(group, key=lambda key: values.index(records[key]["parameters"][axis])), 2):
                    left, right = records[a], records[b]
                    v0, v1 = left["parameters"][axis], right["parameters"][axis]
                    if v0 == v1 or (axis, a, b) in paired:
                        continue
                    paired.add((axis, a, b))
                    delta = {}
                    for metric in METRICS:
                        s0 = left["metric_signatures"].get(metric)
                        if (s0 and s0 == right["metric_signatures"].get(metric)
                                and metric in left["metrics"] and metric in right["metrics"]):
                            delta[metric] = round(right["metrics"][metric] - left["metrics"][metric], 6)
                    if not delta:
                        continue
                    pairs[axis].append({
                        "id": f"{axis}-{len(pairs[axis])+1:03}", "from": v0, "to": v1, "delta": delta,
                        "configurations": [a, b],
                        "stage_from": left["stage_medians"], "stage_to": right["stage_medians"],
                        "repeat_tpot_stdev": [row["metrics"].get("tpot_ms_stdev") for row in (left, right)],
                    })
    interactions = {axis: [] for axis in spec.matrix}
    for decision in attempts:
        policy = decision["policy"]
        for proposal in decision["proposals"]:
            parent_id = proposal["parent_candidate_id"]
            child_id = f"c-{fingerprint(proposal['parameters'])}"
            child_key = f"{policy}/{child_id}"
            parent_key = f"round0/{parent_id}" if parent_id in seeds else f"{policy}/{parent_id}"
            left, right = records.get(parent_key), records.get(child_key)
            if not left or not right or left["status"] != "COMPLETED" or right["status"] != "COMPLETED":
                continue
            axes = [axis for axis in spec.matrix if left["parameters"][axis] != right["parameters"][axis]]
            if len(axes) > 1:
                for axis in axes:
                    interactions[axis].append(
                        {"configurations": [parent_key, child_key], "changed_axes": axes,
                         "decision": decision["source"]})
    return {"experiment_id": spec.experiment_id, "shared_round0": sorted(seeds),
            "records": records, "decisions": attempts, "confirmation": final,
            "sample_scores": list(scores.values()), "pairs": pairs, "interactions": interactions}


def _statistics(pairs):
    changes = defaultdict(lambda: defaultdict(list))
    for pair in pairs:
        for metric, value in pair["delta"].items():
            changes[pair["from"], pair["to"]][metric].append(value)
    return [
        {"from": v0, "to": v1, "metrics": {
            metric: {"median": median(data), "min": min(data), "max": max(data), "n": len(data)}
            for metric, data in values.items()}}
        for (v0, v1), values in changes.items()
    ]


def _advisor_reply(advisor, folder, name, payload, *, replay):
    path = folder / f"{name}.json"
    instruction = (
        "你是配置影响报告的分析员。综合配对统计及请求窗口，挑选一到三条对理解此参数最有价值的实测变化。"
        "优先呈现通过率、TPOT 和能耗之间的取舍，以及能解释这些变化的 profiler 线索。"
        "不同配对方向相反时，可以选择两条呈现差异。"
        "claims 是字符串列表，每项使用原始配对 ID 和其 effects 内的指标名，中间用 / 分隔。"
        "只选择 JSON 中存在的指标。报告会引用对应实测数值。"
    )
    allowed = sorted({f"{pair['id']}/{key}" for pair in payload["pairs"] for key in pair["effects"]})
    if not allowed:
        raise ValueError(f"No measured pair references for {name}")
    claim_type = Literal[tuple(allowed)]
    response_model = create_model(
        "MeasuredAxisInterpretation", __base__=AxisInterpretation,
        claims=(tuple[claim_type, ...], Field(min_length=1, max_length=3)),
    )
    digest = fingerprint({"instruction": instruction, "evidence": payload})
    if path.is_file():
        archived = _read(path)
        if archived["sha256"] != digest:
            raise ValueError(f"Archived Advisor evidence changed for {name}")
        return response_model.model_validate(archived["reply"])
    if replay:
        raise ValueError(f"Missing archived Advisor interpretation for {name}")
    request = {"sha256": digest, "instruction": instruction, "evidence": payload}

    def render(count, limit):
        prompt = request["effective_instruction"] + "\n" + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        tokens = count(prompt)
        if tokens > limit:
            raise ValueError(f"Impact Advisor chunk {name} needs {tokens} of {limit} input tokens")
        request["input_tokens"], request["input_token_limit"] = tokens, limit
        return prompt

    errors = []
    for attempt in range(2):
        log = folder / f"{name}-{uuid4().hex}.log"
        request["effective_instruction"] = instruction
        if attempt:
            request["effective_instruction"] += " 上一次引用无效。任选一个真实存在的组合，不要自行改写名称。"
        try:
            reply = advisor.propose(render, log, response_model=response_model)
            reply = response_model.model_validate(reply.model_dump(mode="json"))
        except (OSError, ValueError, RuntimeError) as error:
            errors.append({"log": log.name, "error": str(error)})
        else:
            _save(path, {**request, "log": log.name, "prior_errors": errors, "reply": reply.model_dump(mode="json")})
            return reply
    failure = folder / f"{name}-errors.json"
    if failure.exists():
        failure = folder / f"{name}-errors-{uuid4().hex}.json"
    _save(failure, {**request, "errors": errors})
    raise ValueError(f"Impact Advisor could not interpret {name}: {errors[-1]['error']}")


def _links(evidence, pair):
    links = []
    for key in pair["configurations"]:
        row = evidence["records"][key]
        run_id = row["run_ids"][0]
        path = Path(row["directory"]) / "runs" / run_id / "manifest.json"
        links.append(f"[{key.split('/')[-1][2:10]}]({path.as_posix()})")
    return " → ".join(links)


def _observed_effects(pair):
    effects = dict(pair["delta"])
    for metric in sorted(pair["stage_from"].keys() & pair["stage_to"].keys()):
        effects[metric] = round(pair["stage_to"][metric] - pair["stage_from"][metric], 6)
    return effects


def impact_report(root, spec, base, snapshot, comparison, *, replay=False):
    evidence = collect_impact(root, spec, snapshot, comparison)
    _save(root / "configuration_impact_evidence.json", evidence)
    folder = root / "impact_advisor" / "verified_pairs"
    folder.mkdir(parents=True, exist_ok=True)
    settings = AdvisorSettings.model_validate(spec.search.settings["advisor"])
    advisor = None if replay else LocalAdvisor(settings, base)
    lines = [
        "# 配置影响报告", "",
        f"本实验归档包含 {len(evidence['records'])} 条配置测量记录，共享起点计一次。",
        "", "结果基于同协议的单参数配对。正的通过率差代表更多通过样本，正的 TPOT 或能耗差代表开销增加。",
        "本地 Advisor 逐批选择值得关注的配对和指标。文中的差值由归档直接填入。"
        "Profiler 时间窗只提供关联线索。",
        "", "[完整证据与逐题结果](configuration_impact_evidence.json) · [策略对照](comparison.md)", "",
    ]
    for axis, pairs in evidence["pairs"].items():
        lines.extend([f"## `{axis}`", ""])
        measured = {str(row["parameters"][axis]) for row in evidence["records"].values()}
        compared = {str(pair[end]) for pair in pairs for end in ("from", "to")}
        missing = [str(value) for value in spec.matrix[axis] if str(value) not in compared]
        if missing:
            lines.extend(["单参数证据不足的值：" + "、".join(
                f"`{value}`" + ("（有实测）" if value in measured else "（未实测）") for value in missing), ""])
        if count := len(evidence["interactions"][axis]):
            lines.extend([f"另有 {count} 条父子路径同时变更多个参数，可在完整证据中查看。", ""])
        if not pairs:
            continue
        summaries = _statistics(pairs)
        lines.extend(["| 参数变化 | 指标 | 中位差 | 范围 | 配对数 |", "|---|---|---:|---:|---:|"])
        for summary in summaries:
            for metric, stats in summary["metrics"].items():
                multiplier = 100 if metric == "overall_pass_rate" else 1
                label = "通过率（百分点）" if metric == "overall_pass_rate" else metric
                lines.append(f"| {summary['from']} → {summary['to']} | {label} | "
                             f"{stats['median']*multiplier:+.4g} | "
                             f"{stats['min']*multiplier:+.4g} … {stats['max']*multiplier:+.4g} | {stats['n']} |")
        lines.append("")
        lookup = {pair["id"]: {**pair, "effects": _observed_effects(pair)} for pair in pairs}
        replies = []
        for start in range(0, len(pairs), 24):
            chunk = pairs[start:start + 24]
            compact = [{"id": pair["id"], "from": pair["from"], "to": pair["to"],
                        "effects": lookup[pair["id"]]["effects"], "repeat_tpot_stdev": pair["repeat_tpot_stdev"]}
                       for pair in chunk]
            index = start // 24 + 1
            payload = {"axis": axis, "chart": _statistics(chunk), "pairs": compact}
            replies.append(_advisor_reply(advisor, folder, f"{axis}-{index:03}", payload, replay=replay))
        lines.extend(["**本地 Advisor 选出的对照**", ""])
        for reply in replies:
            for claim in reply.claims:
                pair_id, key = claim.rsplit("/", 1)
                pair = lookup[pair_id]
                change = pair["effects"][key]
                label = "通过率（百分点）" if key == "overall_pass_rate" else key
                value = change * 100 if key == "overall_pass_rate" else change
                lines.append(f"- `{pair['from']}` → `{pair['to']}`，{label} 变化 `{value:+.4g}`。"
                             f" {_links(evidence, pair)}")
        lines.append("")
    path = root / "configuration_impact_report.md"
    write_atomic(path, "\n".join(lines) + "\n")
    return path
