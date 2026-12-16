from math import isclose
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, JsonValue, StringConstraints, field_validator, model_validator


def _merge(base: dict, updates: dict) -> dict:
    merged = dict(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_config(path: Path, stack: tuple[Path, ...] = ()) -> dict:
    path = path.resolve()
    if path in stack:
        raise ValueError(f"Configuration include cycle: {path}")
    with path.open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a configuration mapping: {path}")
    includes = data.pop("include", [])
    if not isinstance(includes, list) or not all(isinstance(item, str) for item in includes):
        raise ValueError(f"include must be a list of paths: {path}")
    resolved = {}
    for name in includes:
        resolved = _merge(resolved, _load_config(path.parent / name, (*stack, path)))
    return _merge(resolved, data)


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelSpec(Record):
    model_id: str
    artifact_repo: str
    revision: str
    quantization: str
    path: Path
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class TaskSample(Record):
    schema_version: Literal["1.0"] = "1.0"
    sample_id: str
    source: dict[str, str]
    task: str = "multiple_choice_qa"
    input: dict[str, JsonValue]
    reference: dict[str, JsonValue]
    scorer: str = "tinymmlu"


Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")]
AxisValue = str | int | FiniteFloat | bool
Direction = Literal["min", "max"]


class Contract(Record):
    schema_version: Literal["1.0"] = "1.0"


class PluginSpec(Record):
    name: str = Field(min_length=1)
    settings: dict[str, JsonValue] = Field(default_factory=dict)


class RunProfile(Record):
    collectors: tuple[str, ...] = ()
    warmups: int = Field(default=0, ge=0)
    repeats: int = Field(default=1, ge=1)
    contributes_to_comparison: bool = False
    contributes_to_quality: bool = False
    workload: Identifier = "default"
    schedule: Literal["all", "diagnostic", "confirmation"] = "all"
    score_quality: bool = True


class DumpSettings(Record):
    full_ratio: FiniteFloat = Field(default=1 / 3, ge=0, le=1)
    full_ratio_by_task: dict[str, Annotated[FiniteFloat, Field(ge=0, le=1)]] | None = None
    rocprof_last_only: bool = True


class Objective(Record):
    metric: str
    direction: Direction


class MetricConstraint(Record):
    metric: str
    operator: Literal["<=", ">="]
    value: FiniteFloat

    def accepts(self, observed: float) -> bool:
        return observed <= self.value if self.operator == "<=" else observed >= self.value


class WeightedRanking(Record):
    pass_rate_weight: FiniteFloat = Field(default=0.7, ge=0.7, le=1)
    tpot_weight: FiniteFloat = Field(default=0.15, gt=0, le=1)
    ttft_weight: FiniteFloat = Field(default=0.05, ge=0, le=1)
    energy_weight: FiniteFloat = Field(default=0.10, ge=0, le=1)
    tpot_scale_ms: FiniteFloat = Field(default=40, gt=0)
    ttft_scale_ms: FiniteFloat = Field(default=500, gt=0)
    energy_scale_j_per_100_tokens: FiniteFloat = Field(default=300, gt=0)

    @model_validator(mode="after")
    def check_weights(self):
        total = self.pass_rate_weight + self.tpot_weight + self.ttft_weight + self.energy_weight
        if not isclose(total, 1.0, abs_tol=1e-9):
            raise ValueError("Ranking weights must add up to 1")
        return self


class ResearchGoal(Record):
    objectives: tuple[Objective, ...] = Field(min_length=1)
    constraints: tuple[MetricConstraint, ...] = ()
    tpot_tie_ms: FiniteFloat | None = Field(default=None, ge=0, exclude_if=lambda value: value is None)
    weighted_ranking: WeightedRanking | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def check_tpot_ranking(self):
        if self.tpot_tie_ms is not None and self.weighted_ranking is not None:
            raise ValueError("Weighted ranking and TPOT tie ranking are mutually exclusive")
        if (self.tpot_tie_ms is not None or self.weighted_ranking is not None) and [
            (item.metric, item.direction) for item in self.objectives
        ] != [
            ("overall_pass_rate", "max"), ("tpot_ms", "min"),
        ]:
            raise ValueError("Ranking requires overall pass rate and TPOT objectives")
        return self


class ExperimentSpec(Contract):
    experiment_id: Identifier
    results_dir: Path
    search: PluginSpec
    dataset: PluginSpec
    workloads: dict[Identifier, PluginSpec] = Field(default_factory=dict)
    runtimes: dict[str, PluginSpec] = Field(min_length=1)
    collectors: dict[str, PluginSpec] = Field(default_factory=dict)
    evaluators: tuple[PluginSpec, ...] = ()
    analyzers: tuple[PluginSpec, ...] = ()
    fixed: dict[str, AxisValue] = Field(default_factory=dict)
    matrix: dict[str, tuple[AxisValue, ...]] = Field(default_factory=dict)
    extra_rows: tuple[dict[str, AxisValue], ...] = Field(default=(), exclude_if=lambda v: not v)
    followup_matrix: dict[str, tuple[AxisValue, ...]] = Field(default_factory=dict)
    exclude: tuple[dict[str, AxisValue], ...] = ()
    profiles: dict[Identifier, RunProfile] = Field(min_length=1)
    goal: ResearchGoal
    candidate_budget: int | None = Field(default=None, ge=1)
    simulated: bool = False
    device_id: Identifier | None = None
    thermal_start_max_c: dict[str, FiniteFloat] = Field(default_factory=dict)
    dump: DumpSettings | None = Field(default=None, exclude_if=lambda value: value is None)

    @property
    def search_axes(self):
        # Expand the proposal vocabulary only. The planner never multiplies extra rows.
        axes = dict(self.matrix)
        for row in self.extra_rows:
            for key, value in row.items():
                if key in self.fixed and value == self.fixed[key]:
                    continue
                options = axes[key] if key in axes else (self.fixed[key],)
                if not any(type(value) == type(v) and value == v for v in options):
                    axes[key] = (*options, value)
        return axes

    @field_validator("thermal_start_max_c", mode="before")
    @classmethod
    def clear_inherited_thermal_limits(cls, value):
        return {} if value is None else value

    @classmethod
    def from_file(cls, path: Path) -> "ExperimentSpec":
        return cls.model_validate(_load_config(path))

    @model_validator(mode="after")
    def validate_configuration(self):
        for row in self.extra_rows:
            if row.keys() != self.fixed.keys() | self.matrix.keys():
                raise ValueError("Extra rows must specify every parameter exactly once")
            for key, value in self.fixed.items():
                if key not in {"runtime", "backend"} and (type(row[key]) != type(value) or row[key] != value):
                    raise ValueError(f"Extra row changes fixed parameter {key}")
        if self.fixed.keys() & self.matrix.keys():
            raise ValueError("Fixed parameters and matrix axes must be disjoint")
        if not (self.fixed.keys() | self.matrix.keys()) >= {"runtime"}:
            raise ValueError("The experiment needs a runtime parameter")
        if any(not values for values in self.matrix.values()):
            raise ValueError("Matrix axes cannot be empty")
        if self.followup_matrix.keys() - self.fixed.keys():
            raise ValueError("Follow-up axes must have fixed seed values")
        if any(not values for values in self.followup_matrix.values()):
            raise ValueError("Follow-up axes cannot be empty")
        if any(not rule or rule.keys() - (self.fixed.keys() | self.matrix.keys()) for rule in self.exclude):
            raise ValueError("Exclusion rules must reference one or more configured parameters")
        for profile in self.profiles.values():
            if len(set(profile.collectors)) != len(profile.collectors):
                raise ValueError("A collector may appear only once per profile")
            if set(profile.collectors) - self.collectors.keys():
                raise ValueError("Each profile collector must be configured")
            if profile.workload != "default" and profile.workload not in self.workloads:
                raise ValueError("Each profile workload must be configured")
            if (profile.contributes_to_comparison or profile.contributes_to_quality) and profile.schedule != "all":
                raise ValueError("Selection evidence must use an all-candidate profile")
            if profile.contributes_to_quality and not profile.score_quality:
                raise ValueError("Quality profiles must enable scoring")
        if sum(profile.contributes_to_comparison for profile in self.profiles.values()) != 1:
            raise ValueError("Select exactly one measurement profile for comparison")
        if sum(profile.contributes_to_quality for profile in self.profiles.values()) > 1:
            raise ValueError("Select at most one development quality profile")
        return self


class CandidateProposal(Contract):
    proposal_id: Identifier
    parameters: dict[str, AxisValue]
    rationale: str | None = None
    parent_candidate_id: Identifier | None = None


class Candidate(Contract):
    candidate_id: Identifier
    proposal: CandidateProposal
    supported: bool
    reason: str | None = None


class RunSpec(Contract):
    experiment_id: Identifier
    candidate_id: Identifier
    profile: Identifier
    contributes_to_comparison: bool
    repeat: int = Field(ge=0)
    warmups: int = Field(ge=0)
    collectors: tuple[str, ...]
    parameters: dict[str, AxisValue]
    workload: Identifier = "default"


class DatasetManifest(Contract):
    source: str
    revision: str
    split: str
    fingerprint: str
    sample_ids: tuple[str, ...]
    source_mode: str
    unavailable: dict[str, str] = Field(default_factory=dict)


class InferenceOutput(Contract):
    sample_id: str
    text: str
    native: dict[str, JsonValue] = Field(default_factory=dict)


class RuntimeEvent(Contract):
    run_id: Identifier
    sample_id: str | None = None
    event: str
    timestamp_ns: int = Field(ge=0)
    clock: str
    source: str
    payload: dict[str, JsonValue] = Field(default_factory=dict)


class TelemetrySample(Contract):
    name: str
    timestamp_ns: int = Field(ge=0)
    clock: str
    source: str
    value: FiniteFloat
    unit: str
    domain: str


class RunManifest(Contract):
    run_id: Identifier
    spec: RunSpec
    status: Literal["COMPLETED", "FAILED", "INVALID", "UNSUPPORTED", "INTERRUPTED"]
    started_at: str
    finished_at: str
    simulated: bool
    dataset: DatasetManifest | None = None
    runtime: dict[str, JsonValue] = Field(default_factory=dict)
    hardware: dict[str, JsonValue] = Field(default_factory=dict)
    artifacts: dict[str, str] = Field(default_factory=dict)
    error: str | None = None
    advisor_active: bool | None = None
    start_conditions: dict[str, JsonValue] = Field(default_factory=dict)


class NormalizedObservation(Contract):
    run_id: Identifier
    sample_id: str | None = None
    metric: str
    value: FiniteFloat | None
    unit: str
    scope: str
    domain: str
    method: str
    source: str
    reason: str | None = None

    @model_validator(mode="after")
    def validate_availability(self):
        if (self.value is None) != (self.reason is not None):
            raise ValueError("Missing observations require a reason, measured observations cannot specify one")
        return self


class TaskScore(Contract):
    sample_id: str
    metric: str
    value: FiniteFloat = Field(ge=0, le=1)
    method: str
    passed: bool | None = None


class TrialSummary(Contract):
    candidate_id: Identifier
    parameters: dict[str, AxisValue]
    status: Literal["COMPLETED", "PENDING", "FAILED", "INVALID", "UNSUPPORTED"]
    run_ids: tuple[Identifier, ...] = ()
    partition: str | None = None
    metrics: dict[str, FiniteFloat] = Field(default_factory=dict)
    missing: dict[str, str] = Field(default_factory=dict)
    metric_signatures: dict[str, tuple[str, str, str, str]] = Field(default_factory=dict)
    simulated: bool
    quality: dict[str, JsonValue] = Field(default_factory=dict)
    diagnostics: dict[str, JsonValue] = Field(default_factory=dict)


class FeedbackSummary(Contract):
    experiment_id: Identifier
    trials: tuple[TrialSummary, ...]
    pareto_candidate_ids: tuple[Identifier, ...] = ()


class Recommendation(Contract):
    status: Literal["SELECTED", "PROVISIONAL", "VALIDATED", "NO_FEASIBLE_MEASURED_CANDIDATE", "SIMULATED_SELECTION"]
    selected_candidate_id: Identifier | None = None
    evidence_run_ids: tuple[Identifier, ...] = ()
    confirmation_run_ids: tuple[Identifier, ...] = ()
    confirmation_metrics: dict[str, FiniteFloat] = Field(default_factory=dict)
    weighted_score: FiniteFloat | None = Field(default=None, exclude_if=lambda value: value is None)
    goal: ResearchGoal
