"""统一引擎接口（架构红线 #3）。

GUI 与管道只依赖本模块的 :class:`AsrEngine` 与 :class:`EngineCapabilities`，
永远不 import 具体引擎实现。新增同家族模型只需在注册表里加一条配置。
"""

from __future__ import annotations

import importlib.util
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import ClassVar

from asr_transcriber.core.device import DeviceProfile
from asr_transcriber.core.models import AudioClip, EngineCapabilities, TranscriptResult

#: 引擎内部进度回调：(已处理秒数, 提示文本)
EngineProgressFn = Callable[[float, str], None]
#: 模型加载/下载进度回调：(0~1 比例, 提示文本)
LoadProgressFn = Callable[[float, str], None]


@dataclass(frozen=True)
class EngineContext:
    """创建引擎时注入的运行期依赖（设备、缓存目录、镜像等）。"""

    device: DeviceProfile
    model_dir: Path
    hf_endpoint: str = ""
    options: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class EngineSpec:
    """引擎注册项——"型号"只体现在 ``model_id`` 里。"""

    engine_id: str
    display_name: str
    family: str
    adapter: str
    model_id: str
    extra: str
    description: str = ""
    options: dict[str, object] = field(default_factory=dict)

    @property
    def localized_name(self) -> str:
        """按当前界面语言返回展示名（引擎名本身不随语言变化，仅后缀会被翻译）。"""
        from asr_transcriber.core.i18n import tr

        return tr(self.display_name)

    def to_dict(self) -> dict[str, object]:
        return {
            "engine_id": self.engine_id,
            "display_name": self.display_name,
            "family": self.family,
            "adapter": self.adapter,
            "model_id": self.model_id,
            "extra": self.extra,
            "description": self.description,
        }


def module_available(name: str) -> bool:
    """不 import 目标模块，判断其是否已安装。"""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


class AsrEngine(ABC):
    """ASR 引擎适配器基类。

    子类只需要关心"某个家族怎么跑推理"，不关心抽轨、切块、对齐、写文件。
    """

    #: 家族名，适配器覆盖整个家族（0.6B/1.7B/未来型号共享同一实现）
    family: ClassVar[str] = "base"
    #: 依赖缺失时建议安装的 extras 名称
    extra: ClassVar[str] = "qwen"
    #: 判断依赖是否齐全所需的顶层模块名
    required_modules: ClassVar[tuple[str, ...]] = ()

    def __init__(self, spec: EngineSpec, context: EngineContext) -> None:
        self.spec = spec
        self.context = context
        self._loaded = False
        #: 由管理器注入：首次加载时若需下载模型，用它把进度冒泡到界面
        self.load_progress: LoadProgressFn | None = None

    def set_load_progress(self, callback: LoadProgressFn | None) -> None:
        self.load_progress = callback

    # ---- 能力声明 --------------------------------------------------------
    @abstractmethod
    def capabilities(self) -> EngineCapabilities:
        """自报能力；不需要加载模型即可调用。"""

    # ---- 依赖检测 --------------------------------------------------------
    @classmethod
    def missing_modules(cls) -> list[str]:
        return [name for name in cls.required_modules if not module_available(name)]

    @classmethod
    def dependencies_ready(cls) -> bool:
        return not cls.missing_modules()

    # ---- 生命周期 --------------------------------------------------------
    def load(self) -> None:
        """加载模型权重。可重复调用（幂等）。"""
        self._ensure_loaded()

    def unload(self) -> None:
        """释放模型（切换引擎时调用，避免显存叠加）。"""
        self._release()
        self._loaded = False

    @abstractmethod
    def _ensure_loaded(self) -> None: ...

    def _release(self) -> None:  # noqa: B027  (可选钩子：子类按需覆盖)
        """子类覆盖以释放底层模型。"""

    # ---- 推理 ------------------------------------------------------------
    @abstractmethod
    def transcribe(
        self,
        audio: AudioClip,
        lang: str | None = None,
        *,
        want_timestamps: bool = False,
        progress: EngineProgressFn | None = None,
    ) -> TranscriptResult:
        """把一段音频转成标准化结果。

        Args:
            audio: 音频片段（``offset`` 大于 0 时，返回的时间戳需加上它）。
            lang: 规范化语言代码（``zh``/``en``/``ja``/``None``），适配器负责翻译。
            want_timestamps: 引擎原生支持时间戳时是否要求输出；不支持可忽略。
            progress: 引擎内部的粗略进度回调。
        """

    # ---- 工具 ------------------------------------------------------------
    def describe(self) -> str:
        caps = self.capabilities()
        pieces = [caps.display_name]
        if caps.max_audio_seconds:
            pieces.append(f"单次≤{int(caps.max_audio_seconds)}s")
        pieces.append("原生时间戳" if caps.native_timestamps else "需对齐打轴")
        return " · ".join(pieces)

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return f"<{type(self).__name__} id={self.spec.engine_id} model={self.spec.model_id}>"
