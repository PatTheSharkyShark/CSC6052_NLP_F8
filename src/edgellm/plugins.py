from edgellm.analysis.metrics import NativePerformance, StreamPerformance
from edgellm.collectors.amdsmi import AMDSMICollector, AMDSMISettings
from edgellm.collectors.energy import PackagePower, PackagePowerSettings
from edgellm.collectors.mock import MockCollector
from edgellm.collectors.native_timing import NativeTiming
from edgellm.collectors.linux_sensors import LinuxSensorSettings, LinuxSensors
from edgellm.collectors.nvidia import NvidiaSettings, NvidiaTelemetry
from edgellm.collectors.perf import PerfSettings, PerfTrace
from edgellm.collectors.rocprofv3 import RocprofTrace
from edgellm.core.registry import Registry
from edgellm.core.schema import Record
from edgellm.datasets.mlperf_mobile import MobileDataset, MobileSettings
from edgellm.datasets.mlperf_edge import CompositeSettings, ControlledSpeedDataset, MLPerfDerivedDataset, SpeedSettings
from edgellm.datasets.synthetic import SyntheticDataset
from edgellm.evaluation.ifeval import IFEvalEvaluator
from edgellm.evaluation.bfcl import BFCLEvaluator
from edgellm.evaluation.summarization import RougeLEvaluator, RougeSettings
from edgellm.evaluation.tinymmlu import TinyMMLUEvaluator
from edgellm.explorer.grid import GridSearch
from edgellm.explorer.guided import LLMGuidedSearch
from edgellm.explorer.heuristic import HeuristicSearchPolicy
from edgellm.explorer.map_elites import MapElitesAdvisor, MapElitesSettings
from edgellm.explorer.search import FeedbackSearchSettings, GridThenAdvisor
from edgellm.runtimes.llamacpp import LlamaCppAdapter, LlamaSettings
from edgellm.runtimes.local_text import MLXAdapter, MNNAdapter, MistralAdapter, Snapshot, TransformersAdapter
from edgellm.runtimes.mock import MockRuntime


def default_registry() -> Registry:
    registry = Registry()
    for kind, name, plugin in (
        ("runtime", "mock", MockRuntime), ("dataset", "synthetic", SyntheticDataset),
        ("collector", "native_timing", NativeTiming), ("collector", "mock", MockCollector),
        ("collector", "rocprofv3", RocprofTrace),
        ("evaluator", "tinymmlu", TinyMMLUEvaluator), ("evaluator", "ifeval", IFEvalEvaluator),
        ("evaluator", "bfcl", BFCLEvaluator),
        ("search", "grid", GridSearch), ("analyzer", "native_performance", NativePerformance),
        ("analyzer", "stream_performance", StreamPerformance),
    ):
        registry.register(kind, name, Record, lambda settings, base, factory=plugin: factory())
    registry.register("runtime", "llama_cpp", LlamaSettings, LlamaCppAdapter)
    registry.register("runtime", "transformers", Snapshot, TransformersAdapter)
    registry.register("runtime", "mnn", Snapshot, MNNAdapter)
    registry.register("runtime", "mlx_lm", Snapshot, MLXAdapter)
    registry.register("runtime", "mistralrs", Snapshot, MistralAdapter)
    registry.register("dataset", "mlperf_mobile", MobileSettings, MobileDataset)
    registry.register("dataset", "mlperf_derived_50", CompositeSettings, MLPerfDerivedDataset)
    registry.register("dataset", "controlled_speed", SpeedSettings, ControlledSpeedDataset)
    registry.register("evaluator", "rouge_l", RougeSettings, RougeLEvaluator)
    registry.register("collector", "amd_smi", AMDSMISettings, AMDSMICollector)
    registry.register("collector", "nvidia_smi", NvidiaSettings, NvidiaTelemetry)
    registry.register("collector", "linux_sensors", LinuxSensorSettings, LinuxSensors)
    registry.register("collector", "perf", PerfSettings, PerfTrace)
    registry.register("collector", "package_power", PackagePowerSettings, PackagePower)
    registry.register("search", "grid_then_local_advisor", FeedbackSearchSettings, GridThenAdvisor)
    registry.register("search", "map_elites_local_advisor", MapElitesSettings, MapElitesAdvisor)
    registry.register("search", "llm_guided_search", MapElitesSettings, LLMGuidedSearch)
    registry.register("search", "heuristic_local_search", MapElitesSettings, HeuristicSearchPolicy)
    registry.discover()
    return registry
