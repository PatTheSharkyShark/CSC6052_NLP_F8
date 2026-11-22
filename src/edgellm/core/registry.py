from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from edgellm.core.schema import PluginSpec

PluginKind = Literal["runtime", "dataset", "collector", "evaluator", "search", "analyzer"]


class Registry:
    def __init__(self):
        self._plugins = {}

    def register(self, kind: PluginKind, name: str, schema: type[BaseModel], factory: Callable):
        key = (kind, name)
        if key in self._plugins:
            raise ValueError(f"Plugin already registered: {kind}/{name}")
        self._plugins[key] = (schema, factory)

    def discover(self, group: str = "edgellm.plugins") -> None:
        for extension in sorted(entry_points(group=group), key=lambda item: item.name):
            extension.load()(self)

    def create(self, kind: PluginKind, spec: PluginSpec, base_dir: Path):
        key = (kind, spec.name)
        if key not in self._plugins:
            raise ValueError(f"Unknown plugin: {kind}/{spec.name}")
        schema, factory = self._plugins[key]
        return factory(schema.model_validate(spec.settings), base_dir)
