import argparse
import json
import sys
from pathlib import Path

import yaml

from edgellm.analysis.recommend import recommend
from edgellm.analysis.run_log import RUN_LOG_FILENAME
from edgellm.core.schema import ExperimentSpec, FeedbackSummary, MetricConstraint, Recommendation, ResearchGoal
from edgellm.experiment import Experiment
from edgellm.feedback_comparison import POLICIES, compare_feedback

DEFAULT_CONFIG = Path("configs/experiments/mvp_2x2.yaml")


def _report(args) -> None:
    analysis = args.results / "analysis"
    filenames = {"compare": "tradeoffs.csv", "feedback": "feedback.json", "recommend": "recommendations.json"}
    published = (analysis / filenames[args.command]).read_text(encoding="utf-8")
    if args.command != "recommend" or (args.ttft_ms is None and args.min_quality is None):
        print(published, end="")
        return

    prior = Recommendation.model_validate_json(published)
    feedback = FeedbackSummary.model_validate_json((analysis / "feedback.json").read_text(encoding="utf-8"))
    overrides = {"ttft_ms": ("<=", args.ttft_ms), "tinymmlu_accuracy": (">=", args.min_quality)}
    changes = {
        metric: MetricConstraint(metric=metric, operator=operator, value=value)
        for metric, (operator, value) in overrides.items() if value is not None
    }
    rules = tuple(rule for rule in prior.goal.constraints if rule.metric not in changes) + tuple(changes.values())
    goal = ResearchGoal(objectives=prior.goal.objectives, constraints=rules)
    locked = yaml.safe_load((args.results / "experiment.yaml").read_text(encoding="utf-8"))
    spec = ExperimentSpec.model_validate(locked["experiment"])
    if any(profile.schedule == "confirmation" for profile in spec.profiles.values()):
        selected = next((trial for trial in feedback.trials if trial.candidate_id == prior.selected_candidate_id), None)
        valid = prior.status == "VALIDATED" and selected is not None and all(
            rule.metric in prior.confirmation_metrics and rule.metric in selected.metrics
            and rule.accepts(prior.confirmation_metrics[rule.metric]) and rule.accepts(selected.metrics[rule.metric])
            for rule in rules
        )
        updated = (
            prior.model_copy(update={"goal": goal}) if valid
            else Recommendation(status="NO_FEASIBLE_MEASURED_CANDIDATE", goal=goal)
        )
        print(updated.model_dump_json(indent=2))
        return
    simulated = bool(feedback.trials and feedback.trials[0].simulated)
    print(recommend(feedback.trials, goal, simulated=simulated).model_dump_json(indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench")
    commands = parser.add_subparsers(dest="command", required=True)

    probe_cmd = commands.add_parser("probe", help="Check dataset, models and installed runtime capabilities")
    probe_cmd.add_argument("--device", choices=["amd"], default="amd")
    probe_cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    run_cmd = commands.add_parser("run", help="Execute or resume the profiles in an experiment")
    run_cmd.add_argument("config", type=Path)
    run_cmd.add_argument("--retry-failed", action="store_true", help="Retry failed run slots")
    comparison_cmd = commands.add_parser("compare-feedback", help="Run or report the paired 09a feedback experiment")
    comparison_cmd.add_argument("config", type=Path)
    comparison_cmd.add_argument("--retry-failed", action="store_true")
    comparison_cmd.add_argument("--report-only", action="store_true")
    plan_cmd = commands.add_parser("plan", help="Expand and check an experiment matrix")
    plan_cmd.add_argument("config", type=Path)
    observatory = commands.add_parser("observatory", help="Export a read-only offline dashboard from an existing archive")
    observatory.add_argument("archive", type=Path)
    observatory.add_argument("--output", type=Path)
    observatory.add_argument("--basic-archive", type=Path, help="Use a separate historical Basic source in the same dashboard")
    observatory.add_argument("--run", help="Export one bounded timeline window from this run")
    observatory.add_argument("--branch", choices=(*POLICIES, "archive"))
    observatory.add_argument("--request", help="Select an archived request by sample ID")
    observatory.add_argument("--start-ms", type=float, default=0)
    observatory.add_argument("--duration-ms", type=float, default=30)
    sustained_cmd = commands.add_parser("sustained", help="Prepare an independent sustained assessment from an archived winner")
    sustained_cmd.add_argument("archive", type=Path)
    sustained_cmd.add_argument("--branch", choices=POLICIES, required=True)
    sustained_cmd.add_argument("--execute", action="store_true", help="Run the 10-minute assessment; default prints the archived-input plan")
    sustained_cmd.add_argument("--smoke", action="store_true", help="Use a separate 15-second smoke assessment")
    datasets_cmd = commands.add_parser("datasets", help="Validate pinned evaluation data")
    dataset_commands = datasets_cmd.add_subparsers(dest="dataset_command", required=True)
    verify_cmd = dataset_commands.add_parser("verify")
    verify_cmd.add_argument("config", type=Path)
    for command in ("compare", "recommend", "feedback"):
        report_cmd = commands.add_parser(command, help=f"Read {command} results for an experiment")
        report_cmd.add_argument("results", type=Path)
        if command == "recommend":
            report_cmd.add_argument("--ttft-ms", type=float)
            report_cmd.add_argument("--min-quality", type=float, help="Minimum TinyMMLU accuracy")

    args = parser.parse_args(argv)
    try:
        if args.command == "sustained":
            from edgellm.sustained import sustained

            print(json.dumps(sustained(args.archive, args.branch, execute=args.execute, smoke=args.smoke), indent=2))
            return 0
        if args.command == "observatory":
            from edgellm.dashboard.export import export_dashboard, export_window
            if args.run and args.basic_archive:
                raise ValueError("Select a single source for window export")
            path = export_window(args.archive, args.output, args.run, args.branch, start_ms=args.start_ms,
                                 duration_ms=args.duration_ms, request=args.request) if args.run else (
                export_dashboard(args.archive, args.output, basic_archive=args.basic_archive)
            )
            print(path)
            return 0
        if args.command in {"compare", "recommend", "feedback"}:
            _report(args)
            return 0
        if args.command == "compare-feedback":
            result = compare_feedback(args.config, report_only=args.report_only, retry_failed=args.retry_failed)
            print(json.dumps(result, indent=2))
            return 0
        spec = ExperimentSpec.from_file(args.config)
        if args.command == "run" and spec.search.name in POLICIES:
            result = compare_feedback(args.config, policy=spec.search.name, retry_failed=args.retry_failed)
            print(json.dumps(result, indent=2))
            return 0
        experiment = Experiment(spec, args.config.resolve().parent)
        if args.command == "plan":
            print(json.dumps(experiment.plan(), indent=2))
            return 0
        if args.command == "datasets":
            dataset, _ = experiment.dataset.snapshot()
            print(dataset.model_dump_json(indent=2))
            return 0
        if args.command == "probe":
            result = experiment.probe()
            print(json.dumps(result, indent=2))
            return 0 if result["ready"] else 1

        directory, feedback, recommendation = experiment.run(retry_failed=args.retry_failed)
        print(json.dumps({
            "experiment_dir": str(directory),
            "run_log": str(directory / RUN_LOG_FILENAME),
            "trials": {trial.candidate_id: trial.status for trial in feedback.trials},
            "recommendation": recommendation.model_dump(mode="json"),
        }, indent=2))
        completed = any(trial.status == "COMPLETED" for trial in feedback.trials)
        failed = any(trial.status in {"FAILED", "INVALID"} or trial.missing.get("profiles") for trial in feedback.trials)
        return 0 if completed and not failed else 1
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as error:
        print(f"bench: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
