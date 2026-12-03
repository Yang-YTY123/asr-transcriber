"""角色接口定义：对齐器只是"角色"的一种，未来可扩展说话人分离、标点等。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, runtime_checkable

from asr_transcriber.core.device import DeviceProfile
from asr_transcriber.core.models import AudioClip, Word


@dataclass(frozen=True)
class RoleContext:
    """创建角色实现时的运行期上下文。"""

    device: DeviceProfile
    model_dir: Path
    options: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class RoleSpec:
    """注册项：把"角色 + 实现"绑定到具体模型。"""

    role: str
    role_id: str
    display_name: str
    factory: Callable[[RoleContext], object]
    extra: str = ""
    required_modules: tuple[str, ...] = ()
    description: str = ""
    #: 该角色实现绑定的模型（自定义实现可留空）
    model_id: str = ""

    @property
    def localized_name(self) -> str:
        """界面显示名（随界面语言切换）。"""
        from asr_transcriber.core.i18n import tr

        return tr(self.display_name)


@dataclass(frozen=True)
class AlignerCapabilities:
    """对齐器自报能力，管道据此决定是否/如何打轴。"""

    aligner_id: str
    display_name: str
    languages: tuple[str, ...] = ()
    max_audio_seconds: float | None = 300.0
    unit: str = "char"  # char / word
    notes: str = ""

    def supports_language(self, code: str | None) -> bool:
        if not code or code == "auto" or not self.languages:
            return True
        return code in self.languages


@runtime_checkable
class AlignerProtocol(Protocol):
    """对齐角色契约：输入音频 + 任意文本，输出时间轴；与哪个 ASR 引擎无关。"""

    def capabilities(self) -> AlignerCapabilities: ...

    def load(self) -> None: ...

    def unload(self) -> None: ...

    def align(self, audio: AudioClip, text: str, language: str | None = None) -> list[Word]: ...
