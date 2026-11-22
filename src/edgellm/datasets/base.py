from typing import Protocol

from edgellm.core.schema import AxisValue, DatasetManifest, TaskSample


class DatasetProvider(Protocol):
    def rejection(self, parameters: dict[str, AxisValue]) -> str | None: ...
    def snapshot(self) -> tuple[DatasetManifest, tuple[TaskSample, ...]]: ...


def workload_samples(snapshot):
    source = snapshot[1]
    return source() if callable(source) else source
