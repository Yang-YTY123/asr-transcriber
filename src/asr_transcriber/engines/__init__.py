"""引擎适配器包。

对外只暴露"创建引擎 / 查能力 / 列型号"等与具体模型无关的 API。
"""

from asr_transcriber.engines.base import (
    AsrEngine,
    EngineContext,
    EngineProgressFn,
    EngineSpec,
    LoadProgressFn,
)
from asr_transcriber.engines.manager import EngineManager, capabilities_for
from asr_transcriber.engines.registry import (
    engine_available,
    get_spec,
    list_specs,
    missing_dependencies,
)

__all__ = [
    "AsrEngine",
    "EngineContext",
    "EngineManager",
    "EngineProgressFn",
    "EngineSpec",
    "LoadProgressFn",
    "capabilities_for",
    "engine_available",
    "get_spec",
    "list_specs",
    "missing_dependencies",
]
